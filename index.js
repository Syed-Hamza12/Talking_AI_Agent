import 'dotenv/config';
import express from 'express';
import { createServer } from 'http';
import { WebSocketServer, WebSocket } from 'ws';
import path from 'path';
import { fileURLToPath } from 'url';
import fs from 'fs';
import { SYSTEM_PROMPT } from './prompt.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = process.env.PORT || 3001;
const GEMINI_API_KEY = process.env.GEMINI_API_KEY;
const MODEL_ID = process.env.MODEL_ID || 'gemini-3.8-live';
const VOICE_NAME = 'Puck';
const API_VERSION = 'v1beta';

// ---------------- Tunable settings ----------------
// How long the visitor must be silent before Gemini decides "they finished".
// Configurable via env var (default: 1200ms per Milestone 3 decision)
const END_OF_SPEECH_SILENCE_MS = Number(process.env.VAD_SILENCE_MS) || 1200;
const PREFIX_PADDING_MS = Number(process.env.VAD_PREFIX_PADDING_MS) || 200;
const START_OF_SPEECH_SENSITIVITY = process.env.VAD_START_SENSITIVITY || 'START_SENSITIVITY_LOW';
const END_OF_SPEECH_SENSITIVITY = process.env.VAD_END_SENSITIVITY || 'END_SENSITIVITY_LOW';

// Keeps the conversation memory small so the free-tier token quota is not exhausted.
// If Gemini rejects the setup message after you enable this, set it to false.
const USE_CONTEXT_COMPRESSION = true;
const RECONNECT_BASE_MS = 1000;
const RECONNECT_MAX_MS = 8000;
const MAX_HISTORY_TURNS = 60;

if (!GEMINI_API_KEY) {
  console.error('[SERVER ERROR] GEMINI_API_KEY is not defined in root .env');
  process.exit(1);
}

const app = express();
const server = createServer(app);
const wss = new WebSocketServer({ server, path: '/live' });

app.get('/health', (req, res) => {
  res.json({ status: 'ok', model: MODEL_ID, timestamp: new Date().toISOString() });
});

// Serve client dist if it exists (Expo production mode)
const clientDistPath = path.join(__dirname, '../client/dist');
if (fs.existsSync(clientDistPath)) {
  console.log(`[SERVER] Serving static client from: ${clientDistPath}`);
  app.use(express.static(clientDistPath));
  // app.use fallback works on both Express 4 and 5 (app.get('*') crashes on Express 5)
  app.use((req, res, next) => {
    if (req.method !== 'GET') return next();
    res.sendFile(path.join(clientDistPath, 'index.html'));
  });
}

function getGeminiWebSocketUrl() {
  if (process.env.GEMINI_WS_URL_OVERRIDE) return process.env.GEMINI_WS_URL_OVERRIDE; // testing only
  const method = 'BidiGenerateContent';
  return `wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.${API_VERSION}.GenerativeService.${method}?key=${GEMINI_API_KEY}`;
}

// Recent conversation is given to Gemini as plain text in the system prompt.
// (Sending it as "client content" made the session ignore the visitor's voice.)
function buildMemoryText(history) {
  const recent = (history || []).slice(-8);
  if (recent.length === 0) return '';
  const lines = recent.map(
    (t) => `${t.role === 'user' ? 'Visitor' : 'You'}: ${String(t.text || '').slice(0, 300)}`
  );
  return `\n\nEARLIER IN THIS CONVERSATION (memory only; do not repeat the welcome, continue naturally):\n${lines.join('\n')}`;
}

function buildSetupMessage(history) {
  const modelName = MODEL_ID.startsWith('models/') ? MODEL_ID : `models/${MODEL_ID}`;
  const setup = {
    model: modelName,
    generationConfig: {
      responseModalities: ['AUDIO'],
      speechConfig: {
        voice_config: { prebuilt_voice_config: { voice_name: VOICE_NAME } }
      }
    },
    systemInstruction: { parts: [{ text: SYSTEM_PROMPT + buildMemoryText(history) }] },
    inputAudioTranscription: {},
    outputAudioTranscription: {},
    realtimeInputConfig: {
      automatic_activity_detection: {
        start_of_speech_sensitivity: START_OF_SPEECH_SENSITIVITY,
        end_of_speech_sensitivity: END_OF_SPEECH_SENSITIVITY,
        prefix_padding_ms: PREFIX_PADDING_MS,
        silence_duration_ms: END_OF_SPEECH_SILENCE_MS
      }
    }
  };
  if (USE_CONTEXT_COMPRESSION) {
    setup.contextWindowCompression = { slidingWindow: {} };
  }
  return { setup };
}

// Turns "Moi. Moi. Moi." / "मैं मैं मैं मैं" style junk into a neutral marker
function cleanUserText(raw) {
  const text = (raw || '').trim();
  if (!text) return '';
  const tokens = text
    .toLowerCase()
    .replace(/[.,!?؟،۔]/g, ' ')
    .split(/\s+/)
    .filter(Boolean);
  if (tokens.length >= 3 && new Set(tokens).size === 1) return tokens[0];
  return text;
}

// Short acknowledgements. If the visitor says ONLY these, the robot must not answer again.
const BACKCHANNEL_WORDS = new Set([
  'acha', 'achha', 'accha', 'achcha', 'ok', 'okay', 'hmm', 'hm', 'hmmm', 'haan', 'han', 'ji', 'jee',
  'yes', 'yeah', 'right', 'oh', 'ah', 'aha', 'uh', 'huh', 'theek', 'thik', 'hai',
  'اچھا', 'ہاں', 'جی', 'ہمم', 'ٹھیک', 'ہوں', 'اوہ', 'ہے',
  'अच्छा', 'हाँ', 'हां', 'जी', 'हम्म', 'ठीक', 'ओह', 'है',
]);

function isBackchannel(text) {
  const tokens = (text || '')
    .toLowerCase()
    .replace(/[.,!?؟،۔'"…\-]/g, ' ')
    .split(/\s+/)
    .filter(Boolean);
  return tokens.length > 0 && tokens.length <= 3 && tokens.every((t) => BACKCHANNEL_WORDS.has(t));
}

// Only ONE browser window may talk to the robot at a time (two windows = two voices at once)
let activeClient = null;

wss.on('connection', (clientWs) => {
  console.log('[WS] Browser connected to /live');
  if (activeClient && activeClient !== clientWs && activeClient.readyState === WebSocket.OPEN) {
    console.log('[WS] An older browser window was still open. Closing it so only one voice plays.');
    activeClient.close(4000, 'replaced');
  }
  activeClient = clientWs;

  let geminiWs = null;
  let geminiSessionGeneration = 0; // Monotonically increasing generation number for session ownership
  let isGeminiReady = false;
  let isClosing = false;
  let reconnectTimer = null;
  let reconnectAttempts = 0;
  let suppressInterruptedModelTurn = false;
  let audioChunkCount = 0;
  let droppedAudioChunkCount = 0;
  const historyTurns = [];

  let activeTurnUserBuffer = [];
  let aiTurnBuffer = [];
  let lastCommittedUserText = '';
  let deliveredAiText = '';
  let lastInputTranscriptTime = 0;
  let isInterruptedGeneration = false;
  let isPostInterrupt = false;
  let pendingResetRequestId = null;
  let isSessionResetting = false;

  // Gate constants
  const MAX_GATE_HOLD_MS = 300;
  const MIN_STABILITY_MS = 200;
  const MAX_BUFFER_BYTES = 32768; // 32 KB ~ 680 ms of 24 kHz Int16 audio
  const MAX_QUEUED_EVENTS = 25;
  const RECOVERY_INACTIVITY_MS = 3000;

  // Gate state: 'IDLE', 'GATE_BUFFERING', 'SERVER_AUDIO_TRANSMITTING', 'SUPPRESSED'
  let gateState = 'IDLE';
  let pendingGateQueue = [];
  let currentGateQueueBytes = 0;
  let gateDeadlineTimer = null;
  let recoveryInactivityTimer = null;

  // Unassigned / quarantine buffers
  const unassignedTranscriptionQuarantine = [];
  const ambiguousTurnBuffer = [];

  let generationActive = false;
  let muteTurn = false;
  let dropGeneration = false;

  function clearGateTimers() {
    if (gateDeadlineTimer) {
      clearTimeout(gateDeadlineTimer);
      gateDeadlineTimer = null;
    }
  }

  function clearRecoveryTimer() {
    if (recoveryInactivityTimer) {
      clearTimeout(recoveryInactivityTimer);
      recoveryInactivityTimer = null;
    }
  }

  function releaseGate(reason = '') {
    if (gateState === 'SERVER_AUDIO_TRANSMITTING') return;
    clearGateTimers();
    gateState = 'SERVER_AUDIO_TRANSMITTING';
    generationActive = true;
    muteTurn = false;

    if (reason) {
      console.log(`[GATE DECISION] RELEASED (${reason}). Flushing ${pendingGateQueue.length} items (${currentGateQueueBytes} bytes) to browser.`);
    }

    // Drain FIFO queue preserving exact arrival order
    const queue = pendingGateQueue;
    pendingGateQueue = [];
    currentGateQueueBytes = 0;

    for (const item of queue) {
      if (item.isBinary) {
        if (clientWs.readyState === WebSocket.OPEN) {
          clientWs.send(item.data, { binary: true });
        }
      } else if (item.type === 'ai_text') {
        deliveredAiText += (deliveredAiText ? ' ' : '') + item.text;
        sendToClient({ type: 'ai_text', text: item.text });
      }
    }
  }

  function suppressGate(reason = '') {
    if (gateState === 'SUPPRESSED') return;
    clearGateTimers();
    gateState = 'SUPPRESSED';
    muteTurn = true;
    generationActive = false;

    console.log(`[GATE DECISION] SUPPRESSED (${reason}). Purged ${pendingGateQueue.length} items (${currentGateQueueBytes} bytes). 0 audio bytes sent.`);
    pendingGateQueue = [];
    currentGateQueueBytes = 0;
    sendToClient({ type: 'ignored' });
  }

  function evaluateGateAtDeadline() {
    if (gateState !== 'GATE_BUFFERING') return;

    const currentText = cleanUserText(activeTurnUserBuffer.join(''));
    const now = Date.now();
    const timeSinceLastUpdate = now - lastInputTranscriptTime;

    // Condition to suppress:
    // 1. Text is an isolated backchannel.
    // 2. Text has remained unchanged for at least MIN_STABILITY_MS (200 ms).
    if (currentText && isBackchannel(currentText) && timeSinceLastUpdate >= MIN_STABILITY_MS) {
      suppressGate(`Isolated backchannel "${currentText}" confirmed stable for ${timeSinceLastUpdate} ms >= ${MIN_STABILITY_MS} ms`);
    } else {
      // Fail-open: text is empty, ambiguous, updated recently, or meaningful
      releaseGate(`Deadline reached (300 ms): text="${currentText}", age=${timeSinceLastUpdate} ms -> Fail-open`);
    }
  }

  function checkImmediateGateRelease() {
    if (gateState !== 'GATE_BUFFERING') return;

    const currentText = cleanUserText(activeTurnUserBuffer.join(''));
    if (currentText && !isBackchannel(currentText)) {
      releaseGate(`Meaningful speech observed: "${currentText}"`);
    }
  }

  function bufferOutgoingEvent(item) {
    if (gateState === 'SUPPRESSED') return;

    if (gateState === 'SERVER_AUDIO_TRANSMITTING') {
      // Direct stream
      if (item.isBinary) {
        if (clientWs.readyState === WebSocket.OPEN) {
          clientWs.send(item.data, { binary: true });
        }
      } else if (item.type === 'ai_text') {
        deliveredAiText += (deliveredAiText ? ' ' : '') + item.text;
        sendToClient({ type: 'ai_text', text: item.text });
      }
      return;
    }

    // In GATE_BUFFERING state
    const itemBytes = item.isBinary ? item.data.byteLength || item.data.length || 0 : (item.text ? item.text.length : 0);
    currentGateQueueBytes += itemBytes;
    pendingGateQueue.push(item);

    // Hard resource limits check
    if (currentGateQueueBytes > MAX_BUFFER_BYTES || pendingGateQueue.length > MAX_QUEUED_EVENTS) {
      console.warn(`[GATE OVERFLOW] Limit exceeded (${currentGateQueueBytes} bytes, ${pendingGateQueue.length} events) -> Immediate fail-open`);
      releaseGate('Buffer resource limit exceeded');
    }
  }

  function resetGateForNewTurn() {
    clearGateTimers();
    gateState = 'IDLE';
    pendingGateQueue = [];
    currentGateQueueBytes = 0;
    deliveredAiText = '';
    generationActive = false;
    muteTurn = false;
    dropGeneration = false;
    suppressInterruptedModelTurn = false;
  }

  function sendToClient(msg) {
    if (clientWs.readyState !== WebSocket.OPEN) return;
    if (Buffer.isBuffer(msg)) clientWs.send(msg, { binary: true });
    else clientWs.send(typeof msg === 'string' ? msg : JSON.stringify(msg));
  }

  // Saves completed turn to conversation history
  function commitTurnToHistory(userText, aiText, postInterruptFlag = false) {
    const cleanUser = cleanUserText(userText);
    const cleanAi = (aiText || '').trim();
    if (!cleanUser && !cleanAi) return;

    console.log(`[HISTORY COMMIT] User: "${cleanUser}" | AI: "${cleanAi}" (postInterrupt: ${postInterruptFlag})`);
    historyTurns.push({ role: 'user', text: cleanUser, isPostInterrupt: postInterruptFlag });
    if (cleanAi) {
      historyTurns.push({ role: 'model', text: cleanAi });
    }
    if (historyTurns.length > MAX_HISTORY_TURNS) {
      historyTurns.splice(0, historyTurns.length - MAX_HISTORY_TURNS);
    }
    sendToClient({ type: 'turn_complete', userText: cleanUser, aiText: cleanAi });
  }

  function flushTurn(isTurnComplete = false) {
    clearRecoveryTimer();

    if (isTurnComplete) {
      // Normal turn completion
      const fullUserText = cleanUserText(activeTurnUserBuffer.join(''));
      const wasSuppressed = (gateState === 'SUPPRESSED');

      if (!wasSuppressed && (fullUserText || deliveredAiText)) {
        commitTurnToHistory(fullUserText || lastCommittedUserText, deliveredAiText, isPostInterrupt);
      } else if (wasSuppressed) {
        console.log(`[TURN] Suppressed turn completed. Omitted from history.`);
      }

      // Turn is now sealed
      activeTurnUserBuffer = [];
      aiTurnBuffer = [];
      lastCommittedUserText = '';
      isPostInterrupt = false;
      resetGateForNewTurn();
    }
  }

  function scheduleReconnect() {
    if (isClosing || clientWs.readyState !== WebSocket.OPEN) return;
    const delay = Math.min(RECONNECT_MAX_MS, RECONNECT_BASE_MS * 2 ** reconnectAttempts);
    reconnectAttempts++;
    console.log(`[GEMINI] Reconnecting in ${delay} ms (attempt ${reconnectAttempts})...`);
    clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(connectGemini, delay);
  }

  function connectGemini() {
    if (isClosing || clientWs.readyState !== WebSocket.OPEN) return;
    if (geminiWs && (geminiWs.readyState === WebSocket.OPEN || geminiWs.readyState === WebSocket.CONNECTING)) {
      console.log('[GEMINI] Existing session still active or connecting; skipping duplicate connect.');
      return;
    }

    clearTimeout(reconnectTimer);
    reconnectTimer = null;

    geminiSessionGeneration++;
    const currentGeneration = geminiSessionGeneration;
    console.log(`[GEMINI] Connecting to ${MODEL_ID} (Session Generation: ${currentGeneration})...`);

    const ws = new WebSocket(getGeminiWebSocketUrl());
    geminiWs = ws;
    isGeminiReady = false;

    // Helper: Validates if this callback belongs to the current active session
    function isSessionActive() {
      return !isClosing &&
        clientWs.readyState === WebSocket.OPEN &&
        geminiSessionGeneration === currentGeneration &&
        geminiWs === ws;
    }

    ws.on('open', () => {
      if (!isSessionActive()) {
        console.warn(`[GEMINI STALE OPEN] Ignoring open event for generation ${currentGeneration} (active is ${geminiSessionGeneration}).`);
        try { ws.close(); } catch (e) { }
        return;
      }
      console.log(`[GEMINI] Socket open for generation ${currentGeneration}, sending setup...`);
      ws.send(JSON.stringify(buildSetupMessage(historyTurns)));
    });

    ws.on('message', (data) => {
      if (!isSessionActive()) {
        console.warn(`[GEMINI STALE MSG] Ignoring message for generation ${currentGeneration} (active is ${geminiSessionGeneration}).`);
        return;
      }

      try {
        const response = JSON.parse(data.toString('utf-8'));

        if (response.setupComplete) {
          console.log(`[GEMINI] Setup complete. READY for generation ${currentGeneration}.`);
          isGeminiReady = true;
          reconnectAttempts = 0;

          if (isSessionResetting && pendingResetRequestId) {
            const reqId = pendingResetRequestId;
            isSessionResetting = false;
            pendingResetRequestId = null;
            console.log(`[RESET BARRIER] Dispatching session_reset_ack for requestId: ${reqId}, sessionGeneration: ${currentGeneration}`);
            sendToClient({
              type: 'session_reset_ack',
              requestId: reqId,
              sessionGeneration: currentGeneration
            });
          }

          sendToClient({ type: 'ready' });
          return;
        }

        const serverContent = response.serverContent;
        if (!serverContent) return;

        if (serverContent.interrupted) {
          console.log('[GEMINI EVENT] serverContent.interrupted: Visitor interrupted AI speech');
          isInterruptedGeneration = true;
          suppressInterruptedModelTurn = true;
          isPostInterrupt = true;
          clearGateTimers();
          clearRecoveryTimer();

          // Halt and purge any unreleased gate output immediately
          pendingGateQueue = [];
          currentGateQueueBytes = 0;
          gateState = 'IDLE';

          // Tell browser to stop playback immediately
          sendToClient({ type: 'interrupted' });

          // Start anti-hang recovery timer: if 3000ms pass with zero ASR and zero model turns,
          // quarantine any ambiguous uncompleted speech and reset state cleanly.
          recoveryInactivityTimer = setTimeout(() => {
            if (!isSessionActive()) return;
            const danglingText = cleanUserText(activeTurnUserBuffer.join(''));
            if (danglingText) {
              console.log(`[RECOVERY TIMEOUT] Incomplete speech quarantined: "${danglingText}"`);
              ambiguousTurnBuffer.push(danglingText);
            } else {
              console.log('[RECOVERY TIMEOUT] Zero speech transcribed during interruption hold.');
            }
            activeTurnUserBuffer = [];
            isInterruptedGeneration = false;
            resetGateForNewTurn();
          }, RECOVERY_INACTIVITY_MS);

          return;
        }

        if (serverContent.inputTranscription?.text) {
          const chunk = serverContent.inputTranscription.text;
          lastInputTranscriptTime = Date.now();

          // If recovery timer was active, reset it since user is still speaking/ASR is active
          if (recoveryInactivityTimer) {
            clearRecoveryTimer();
            recoveryInactivityTimer = setTimeout(() => {
              if (!isSessionActive()) return;
              const danglingText = cleanUserText(activeTurnUserBuffer.join(''));
              if (danglingText) {
                console.log(`[RECOVERY TIMEOUT] Incomplete speech quarantined: "${danglingText}"`);
                ambiguousTurnBuffer.push(danglingText);
              }
              activeTurnUserBuffer = [];
              isInterruptedGeneration = false;
              resetGateForNewTurn();
            }, RECOVERY_INACTIVITY_MS);
          }

          // Packet classification:
          // If gate is in IDLE and turn is sealed (no pending model turn), route to quarantine
          if (gateState === 'IDLE' && !generationActive && activeTurnUserBuffer.length === 0 && lastCommittedUserText) {
            console.log(`[UNASSIGNED ASR] Received outside active turn window: "${chunk}" -> Quarantined`);
            unassignedTranscriptionQuarantine.push(chunk);
          } else {
            activeTurnUserBuffer.push(chunk);
            console.log(`[USER TRANSCRIPTION CHUNK] "${chunk}" (cumulative: "${activeTurnUserBuffer.join('')}")`);
            sendToClient({ type: 'user_text', text: chunk });
            // Immediate check: if gate is buffering and text becomes meaningful, release immediately!
            checkImmediateGateRelease();
          }
        }

        const hasOutputText = !!serverContent.outputTranscription?.text;
        const hasOutputAudio = Array.isArray(serverContent.modelTurn?.parts) &&
          serverContent.modelTurn.parts.some((part) => part.inlineData?.data);

        // When first model output arrives, initialize gate state if in IDLE
        if ((hasOutputText || hasOutputAudio) && gateState === 'IDLE' && !isInterruptedGeneration && !suppressInterruptedModelTurn) {
          clearRecoveryTimer();
          const initialText = cleanUserText(activeTurnUserBuffer.join(''));

          if (initialText && !isBackchannel(initialText)) {
            // Fast path: meaningful speech already exists! Release immediately with 0 ms added latency
            releaseGate(`Initial transcript already meaningful: "${initialText}"`);
          } else {
            // Transcript is empty or looks like backchannel: begin 300 ms decision window
            gateState = 'GATE_BUFFERING';
            console.log(`[GATE] Started 300 ms decision window (current text: "${initialText}")`);
            clearGateTimers();
            gateDeadlineTimer = setTimeout(evaluateGateAtDeadline, MAX_GATE_HOLD_MS);
          }
        }

        if (hasOutputText && !dropGeneration) {
          if (suppressInterruptedModelTurn) {
            console.log('[INTERRUPT DROP] Discarding trailing model text from interrupted response');
          } else {
            const chunk = serverContent.outputTranscription.text;
            aiTurnBuffer.push(chunk);
            bufferOutgoingEvent({ type: 'ai_text', text: chunk, isBinary: false });
          }
        }

        if (hasOutputAudio && !dropGeneration) {
          if (suppressInterruptedModelTurn) {
            console.log('[INTERRUPT DROP] Discarding trailing model audio from interrupted response');
          } else {
            for (const part of serverContent.modelTurn.parts) {
              if (part.inlineData?.data) {
                const buf = Buffer.from(part.inlineData.data, 'base64');
                bufferOutgoingEvent({ type: 'audio', data: buf, isBinary: true });
              }
            }
          }
        }

        if (serverContent.turnComplete) {
          console.log(`[GEMINI EVENT] serverContent.turnComplete (isInterruptedGeneration: ${isInterruptedGeneration}, suppressInterruptedModelTurn: ${suppressInterruptedModelTurn})`);
          
          if (isInterruptedGeneration || suppressInterruptedModelTurn) {
            // This turnComplete belongs to the TRUNCATED/INTERRUPTED model generation!
            // Commit whatever portion of the AI response was delivered before interruption.
            console.log(`[INTERRUPT CLOSEOUT] Committing delivered AI portion: "${deliveredAiText}"`);
            commitTurnToHistory(lastCommittedUserText, deliveredAiText, false);
            isInterruptedGeneration = false;
            suppressInterruptedModelTurn = false;
            // DO NOT clear activeTurnUserBuffer! Visitor may still be speaking or awaiting response.
          } else {
            // Normal turn completion
            flushTurn(true);
            sendToClient({ type: 'turn_end' });
          }
        }
      } catch (err) {
        console.error('[GEMINI] Error handling message:', err.message);
      }
    });

    ws.on('error', (err) => {
      if (!isSessionActive()) {
        console.warn(`[GEMINI STALE ERROR] Ignoring error for generation ${currentGeneration}: ${err.message}`);
        return;
      }
      console.error(`[GEMINI ERROR] Generation ${currentGeneration}:`, err.message);
    });

    ws.on('close', (code, reason) => {
      if (!isSessionActive()) {
        console.warn(`[GEMINI STALE CLOSE] Ignoring close for generation ${currentGeneration} (active is ${geminiSessionGeneration}).`);
        return;
      }

      console.warn(`[GEMINI] Disconnected (generation ${currentGeneration}, code: ${code}, reason: ${reason || 'none'})`);
      geminiWs = null;
      isGeminiReady = false;

      if (isSessionResetting && pendingResetRequestId) {
        console.error(`[RESET BARRIER] Setup failed for generation ${currentGeneration} during reset`);
        const reqId = pendingResetRequestId;
        isSessionResetting = false;
        pendingResetRequestId = null;
        sendToClient({
          type: 'session_reset_failed',
          requestId: reqId,
          error: `Gemini socket closed before setupComplete (code: ${code})`
        });
      }

      // Safe disconnect cleanup:
      clearGateTimers();
      clearRecoveryTimer();
      pendingGateQueue = [];
      currentGateQueueBytes = 0;

      // Quarantines incomplete user speech so it never pollutes the reconnected session
      const danglingUserText = cleanUserText(activeTurnUserBuffer.join(''));
      if (danglingUserText) {
        console.log(`[DISCONNECT CLEANUP] Quarantining uncompleted user speech across disconnect: "${danglingUserText}"`);
        unassignedTranscriptionQuarantine.push(danglingUserText);
      }
      activeTurnUserBuffer = [];
      aiTurnBuffer = [];
      deliveredAiText = '';
      lastCommittedUserText = '';
      isInterruptedGeneration = false;
      resetGateForNewTurn();

      sendToClient({ type: 'reconnecting' });
      scheduleReconnect();
    });
  }

  clientWs.on('message', (message, isBinary) => {
    if (isBinary) {
      audioChunkCount++;
      if (audioChunkCount % 40 === 0) {
        console.log(`[AUDIO IN] ${audioChunkCount} chunks received from browser (dropped while disconnected: ${droppedAudioChunkCount})`);
      }
      if (geminiWs && isGeminiReady && geminiWs.readyState === WebSocket.OPEN) {
        const buf = Buffer.isBuffer(message) ? message : Buffer.from(message);
        geminiWs.send(
          JSON.stringify({
            realtime_input: {
              audio: { data: buf.toString('base64'), mime_type: 'audio/pcm;rate=16000' }
            }
          })
        );
      } else {
        droppedAudioChunkCount++;
        if (droppedAudioChunkCount % 20 === 1) {
          console.warn(`[AUDIO DROPPED] Gemini not connected/ready. Dropped ${droppedAudioChunkCount} chunks so far. (Not buffering stale disconnected audio).`);
        }
      }
      return;
    }

    try {
      const data = JSON.parse(message.toString('utf-8'));
      if (data.type === 'init') {
        console.log('[WS] init received');
        if (Array.isArray(data.history) && data.history.length > 0) {
          historyTurns.length = 0;
          data.history.forEach((item) => historyTurns.push(item));
          console.log(`[WS] Loaded ${historyTurns.length} history turns`);
        }
        connectGemini();
      } else if (data.type === 'barge_in') {
        // browser stopped the robot locally; drop the rest of that reply
        if (generationActive || gateState === 'GATE_BUFFERING') {
          dropGeneration = true;
          clearGateTimers();
          pendingGateQueue = [];
          currentGateQueueBytes = 0;
          gateState = 'IDLE';
          console.log('[WS] Barge-in: dropping the rest of the current reply');
        }
      } else if (data.type === 'reset_session') {
        const requestId = data.requestId || 'req_' + Date.now();
        console.log(`[WS] reset_session received (requestId: ${requestId}): establishing reset barrier`);
        isSessionResetting = true;
        pendingResetRequestId = requestId;

        historyTurns.length = 0;
        activeTurnUserBuffer.length = 0;
        aiTurnBuffer.length = 0;
        unassignedTranscriptionQuarantine.length = 0;
        ambiguousTurnBuffer.length = 0;
        lastCommittedUserText = '';
        deliveredAiText = '';
        clearGateTimers();
        clearRecoveryTimer();
        pendingGateQueue = [];
        currentGateQueueBytes = 0;
        resetGateForNewTurn();
        if (geminiWs) {
          try { geminiWs.close(); } catch (e) { }
          geminiWs = null;
        }
        connectGemini();
      }
    } catch (err) {
      console.error('[WS] Bad client message:', err.message);
    }
  });

  clientWs.on('close', () => {
    console.log('[WS] Browser disconnected');
    if (activeClient === clientWs) activeClient = null;
    isClosing = true;
    clearTimeout(reconnectTimer);
    clearGateTimers();
    clearRecoveryTimer();
    pendingGateQueue = [];
    currentGateQueueBytes = 0;
    if (geminiWs) {
      try { geminiWs.close(); } catch (e) { }
      geminiWs = null;
    }
  });

  clientWs.on('error', (err) => console.error('[WS ERROR]', err.message));
});

server.listen(PORT, '0.0.0.0', () => {
  console.log(`[EXPRESS] AI Agent server listening on http://localhost:${PORT}`);
});