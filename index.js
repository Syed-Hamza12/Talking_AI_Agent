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
// Lower = faster reply. Higher = robot waits longer during long sentences / thinking pauses.
const END_OF_SPEECH_SILENCE_MS = 800;
const PREFIX_PADDING_MS = 200;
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
        start_of_speech_sensitivity: 'START_SENSITIVITY_LOW',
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
  let isGeminiReady = false;
  let isClosing = false;
  let reconnectTimer = null;
  let reconnectAttempts = 0;
  let audioChunkCount = 0;
  const historyTurns = [];

  let userTurnBuffer = [];
  let aiTurnBuffer = [];

  let generationActive = false; // robot reply is currently being streamed to the browser
  let muteTurn = false;         // this turn was only "acha/ok/hmm": throw the reply away
  let dropGeneration = false;   // browser cut the robot locally: drop the rest of that reply

  function shouldDropReply() {
    if (dropGeneration || muteTurn) return true;
    const said = userTurnBuffer.join('');
    if (said && isBackchannel(said)) {
      muteTurn = true;
      console.log(`[TURN] Visitor only said "${said.trim()}" -> not answering`);
      sendToClient({ type: 'ignored' });
      return true;
    }
    return false;
  }

  function sendToClient(msg) {
    if (clientWs.readyState !== WebSocket.OPEN) return;
    if (Buffer.isBuffer(msg)) clientWs.send(msg, { binary: true });
    else clientWs.send(typeof msg === 'string' ? msg : JSON.stringify(msg));
  }

  // Saves whatever has been said so far as one turn (also used when interrupted)
  function flushTurn() {
    const wasMuted = muteTurn;
    const userText = cleanUserText(userTurnBuffer.join(''));
    const aiText = aiTurnBuffer.join('').trim();
    userTurnBuffer = [];
    aiTurnBuffer = [];
    muteTurn = false;
    dropGeneration = false;
    generationActive = false;
    if (wasMuted) return; // short acknowledgement: not saved, nothing shown
    if (!userText && !aiText) return;

    console.log(`[TURN] User: "${userText}" | AI: "${aiText}"`);
    if (userText) historyTurns.push({ role: 'user', text: userText });
    if (aiText) historyTurns.push({ role: 'model', text: aiText });
    if (historyTurns.length > MAX_HISTORY_TURNS) {
      historyTurns.splice(0, historyTurns.length - MAX_HISTORY_TURNS);
    }
    sendToClient({ type: 'turn_complete', userText, aiText });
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
    if (geminiWs) return; // never run two sessions for one browser

    console.log(`[GEMINI] Connecting to ${MODEL_ID}...`);
    const ws = new WebSocket(getGeminiWebSocketUrl());
    geminiWs = ws;

    ws.on('open', () => {
      console.log('[GEMINI] Socket open, sending setup...');
      ws.send(JSON.stringify(buildSetupMessage(historyTurns)));
    });

    ws.on('message', (data) => {
      try {
        const response = JSON.parse(data.toString('utf-8'));

        if (response.setupComplete) {
          console.log('[GEMINI] Setup complete. READY.');
          isGeminiReady = true;
          reconnectAttempts = 0;

          sendToClient({ type: 'ready' });
          return;
        }

        const serverContent = response.serverContent;
        if (!serverContent) return;

        if (serverContent.interrupted) {
          console.log('[GEMINI] Interrupted by visitor');
          flushTurn(); // keep what was already said instead of throwing it away
          sendToClient({ type: 'interrupted' });
          return;
        }

        if (serverContent.inputTranscription?.text) {
          const chunk = serverContent.inputTranscription.text;
          userTurnBuffer.push(chunk);
          console.log(`[USER] ${chunk}`);
          sendToClient({ type: 'user_text', text: chunk });

          // Reply already started but the visitor only said "acha": cut it, do not repeat anything
          if (generationActive && !muteTurn && isBackchannel(userTurnBuffer.join(''))) {
            muteTurn = true;
            sendToClient({ type: 'interrupted' });
            sendToClient({ type: 'ignored' });
          }
        }

        // Decide once per message whether the robot's reply (if any) should reach the browser
        const hasReply =
          !!serverContent.outputTranscription?.text ||
          (Array.isArray(serverContent.modelTurn?.parts) &&
            serverContent.modelTurn.parts.some((part) => part.inlineData?.data));
        const dropReply = hasReply ? shouldDropReply() : false;

        if (serverContent.outputTranscription?.text && !dropReply) {
          const chunk = serverContent.outputTranscription.text;
          aiTurnBuffer.push(chunk);
          generationActive = true;
          console.log(`[AI] ${chunk}`);
          sendToClient({ type: 'ai_text', text: chunk });
        }

        if (Array.isArray(serverContent.modelTurn?.parts) && !dropReply) {
          for (const part of serverContent.modelTurn.parts) {
            if (part.inlineData?.data) {
              generationActive = true;
              sendToClient(Buffer.from(part.inlineData.data, 'base64'));
            }
          }
        }

        if (serverContent.turnComplete) {
          flushTurn();
          sendToClient({ type: 'turn_end' });
        }
      } catch (err) {
        console.error('[GEMINI] Error handling message:', err.message);
      }
    });

    ws.on('error', (err) => {
      console.error('[GEMINI ERROR]', err.message);
    });

    ws.on('close', (code, reason) => {
      console.warn(`[GEMINI] Disconnected (code: ${code}, reason: ${reason || 'none'})`);
      if (geminiWs === ws) geminiWs = null;
      isGeminiReady = false;
      flushTurn();
      sendToClient({ type: 'reconnecting' });
      scheduleReconnect();
    });
  }

  clientWs.on('message', (message, isBinary) => {
    if (isBinary) {
      audioChunkCount++;
      if (audioChunkCount % 40 === 0) {
        console.log(`[AUDIO IN] ${audioChunkCount} chunks received from browser so far`);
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
        // browser stopped the robot locally; Gemini may still be streaming the old reply
        if (generationActive) {
          dropGeneration = true;
          console.log('[WS] Barge-in: dropping the rest of the current reply');
        }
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