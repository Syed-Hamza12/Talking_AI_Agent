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

if (!GEMINI_API_KEY) {
  console.error('[SERVER ERROR] GEMINI_API_KEY is not defined in root .env');
  process.exit(1);
}

const app = express();
const server = createServer(app);
const wss = new WebSocketServer({ server, path: '/live' });

// Health check endpoint
app.get('/health', (req, res) => {
  res.json({
    status: 'ok',
    model: MODEL_ID,
    timestamp: new Date().toISOString()
  });
});

// Serve client dist if it exists (Expo production mode)
const clientDistPath = path.join(__dirname, '../client/dist');
if (fs.existsSync(clientDistPath)) {
  console.log(`[SERVER] Serving static client from: ${clientDistPath}`);
  app.use(express.static(clientDistPath));
  app.get('*', (req, res) => {
    res.sendFile(path.join(clientDistPath, 'index.html'));
  });
}

function getGeminiWebSocketUrl() {
  const method = 'BidiGenerateContent';
  return `wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.${API_VERSION}.GenerativeService.${method}?key=${GEMINI_API_KEY}`;
}

function buildSetupMessage() {
  const modelName = MODEL_ID.startsWith('models/') ? MODEL_ID : `models/${MODEL_ID}`;
  return {
    setup: {
      model: modelName,
      generationConfig: {
        responseModalities: ['AUDIO'],
        speechConfig: {
          voice_config: {
            prebuilt_voice_config: {
              voice_name: VOICE_NAME
            }
          }
        }
      },
      systemInstruction: {
        parts: [
          {
            text: SYSTEM_PROMPT
          }
        ]
      },
      inputAudioTranscription: {},
      outputAudioTranscription: {},
      realtimeInputConfig: {
        automatic_activity_detection: {
          start_of_speech_sensitivity: 'START_SENSITIVITY_LOW'
        }
      },
      historyConfig: {
        initial_history_in_client_content: true
      }
    }
  };
}

wss.on('connection', (clientWs) => {
  console.log('[TRACE-WS] Client connected to /live');

  let geminiWs = null;
  let isGeminiReady = false;
  let isClosing = false;
  let reconnectTimer = null;
  let audioChunkCount = 0;
  const historyTurns = [];

  let userTurnBuffer = [];
  let aiTurnBuffer = [];

  function sendToClient(msg) {
    if (clientWs.readyState === WebSocket.OPEN) {
      if (typeof msg === 'string') {
        clientWs.send(msg);
      } else if (Buffer.isBuffer(msg) || msg instanceof ArrayBuffer || msg instanceof Uint8Array) {
        clientWs.send(msg, { binary: true });
      } else {
        clientWs.send(JSON.stringify(msg));
      }
    }
  }

  function connectGemini() {
    if (isClosing || clientWs.readyState !== WebSocket.OPEN) return;

    const geminiUrl = getGeminiWebSocketUrl();
    console.log(`[TRACE-GEMINI] Connecting WebSocket to ${MODEL_ID}...`);
    geminiWs = new WebSocket(geminiUrl);

    geminiWs.on('open', () => {
      console.log('[TRACE-GEMINI] Socket open, sending setup message...');
      const setupPayload = buildSetupMessage();
      geminiWs.send(JSON.stringify(setupPayload));
    });

    geminiWs.on('message', (data) => {
      try {
        const text = data.toString('utf-8');
        const response = JSON.parse(text);

        if (response.setupComplete) {
          console.log('[TRACE-GEMINI] Setup completed successfully! Gemini Live is READY.');
          isGeminiReady = true;

          // Send preloaded history if present
          if (historyTurns.length > 0) {
            console.log(`[TRACE-GEMINI] Preloading ${historyTurns.length} history turns...`);
            const turnsPayload = historyTurns.slice(-20).map(item => ({
              role: item.role,
              parts: [{ text: item.text }]
            }));

            geminiWs.send(JSON.stringify({
              clientContent: {
                turns: turnsPayload,
                turnComplete: false
              }
            }));
          }

          sendToClient({ type: 'ready' });
          return;
        }

        const serverContent = response.serverContent;
        if (!serverContent) return;

        // Visitor interrupted AI
        if (serverContent.interrupted) {
          console.log('[TRACE-GEMINI] User interrupted AI speech.');
          userTurnBuffer = [];
          aiTurnBuffer = [];
          sendToClient({ type: 'interrupted' });
          return;
        }

        // Live input speech transcription (user speech recognition)
        if (serverContent.inputTranscription && serverContent.inputTranscription.text) {
          const chunk = serverContent.inputTranscription.text;
          userTurnBuffer.push(chunk);
          console.log(`[USER TRANSCRIPT RECEIVED]: "${chunk}"`);
          sendToClient({ type: 'user_text', text: chunk });
        }

        // Live output speech transcription (AI speech)
        if (serverContent.outputTranscription && serverContent.outputTranscription.text) {
          const chunk = serverContent.outputTranscription.text;
          aiTurnBuffer.push(chunk);
          console.log(`[AI TRANSCRIPT RECEIVED]: "${chunk}"`);
          sendToClient({ type: 'ai_text', text: chunk });
        }

        // Model audio output
        if (serverContent.modelTurn && Array.isArray(serverContent.modelTurn.parts)) {
          for (const part of serverContent.modelTurn.parts) {
            if (part.inlineData && part.inlineData.data) {
              const audioBuffer = Buffer.from(part.inlineData.data, 'base64');
              console.log(`[AI AUDIO OUTPUT]: streaming ${audioBuffer.length} bytes back to browser`);
              sendToClient(audioBuffer);
            }
          }
        }

        // Turn complete
        if (serverContent.turnComplete) {
          const fullUserText = userTurnBuffer.join('').trim();
          const fullAiText = aiTurnBuffer.join('').trim();
          console.log(`[TURN COMPLETE] User: "${fullUserText}" | AI: "${fullAiText}"`);

          if (fullUserText) {
            historyTurns.push({ role: 'user', text: fullUserText });
          }
          if (fullAiText) {
            historyTurns.push({ role: 'model', text: fullAiText });
          }

          sendToClient({
            type: 'turn_complete',
            userText: fullUserText,
            aiText: fullAiText
          });

          userTurnBuffer = [];
          aiTurnBuffer = [];
        }
      } catch (err) {
        console.error('[TRACE-GEMINI] Error parsing message:', err.message);
      }
    });

    geminiWs.on('error', (err) => {
      console.error('[TRACE-GEMINI ERROR]', err.message);
      sendToClient({ type: 'error', message: err.message });
    });

    geminiWs.on('close', (code, reason) => {
      console.warn(`[TRACE-GEMINI] Disconnected (code: ${code}, reason: ${reason || 'none'}).`);
      isGeminiReady = false;
      geminiWs = null;

      if (!isClosing && clientWs.readyState === WebSocket.OPEN) {
        console.log('[TRACE-GEMINI] Reconnecting session in 1.5 seconds...');
        clearTimeout(reconnectTimer);
        reconnectTimer = setTimeout(() => {
          connectGemini();
        }, 1500);
      }
    });
  }

  clientWs.on('message', (message, isBinary) => {
    if (isBinary) {
      audioChunkCount++;

      // Audio analysis algorithm: calculate RMS volume & peak amplitude of incoming PCM chunk
      const int16Array = new Int16Array(message.buffer, message.byteOffset, message.byteLength / 2);
      let sumSq = 0;
      let peak = 0;
      for (let i = 0; i < int16Array.length; i++) {
        const val = int16Array[i];
        sumSq += val * val;
        const absVal = Math.abs(val);
        if (absVal > peak) peak = absVal;
      }
      const rms = Math.sqrt(sumSq / int16Array.length);

      if (audioChunkCount % 10 === 1) {
        console.log(
          `[TRACE-AUDIO IN] Chunk #${audioChunkCount} | Samples: ${int16Array.length} | RMS: ${rms.toFixed(1)} | Peak: ${peak} | Status: ${
            rms > 500 ? 'SPEECH DETECTED' : 'QUIET / SILENCE'
          }`
        );
      }

      // Send to Gemini using the exact wire format proven by Python
      if (geminiWs && isGeminiReady && geminiWs.readyState === WebSocket.OPEN) {
        const base64Audio = Buffer.from(message).toString('base64');
        const audioMsg = {
          realtime_input: {
            audio: {
              data: base64Audio,
              mime_type: 'audio/pcm;rate=16000'
            }
          }
        };
        geminiWs.send(JSON.stringify(audioMsg));
      } else {
        if (audioChunkCount % 20 === 1) {
          console.warn('[TRACE-AUDIO] Dropping chunk: Gemini session not ready yet');
        }
      }
    } else {
      try {
        const data = JSON.parse(message.toString('utf-8'));
        if (data.type === 'init') {
          console.log('[TRACE-WS] Received init message from browser');
          if (Array.isArray(data.history) && data.history.length > 0) {
            historyTurns.length = 0;
            data.history.forEach(item => historyTurns.push(item));
            console.log(`[TRACE-WS] Initialized with ${historyTurns.length} history items`);
          }
          connectGemini();
        }
      } catch (err) {
        console.error('[TRACE-WS] Failed to parse client message:', err.message);
      }
    }
  });

  clientWs.on('close', () => {
    console.log('[TRACE-WS] Client disconnected');
    isClosing = true;
    clearTimeout(reconnectTimer);
    if (geminiWs) {
      try {
        geminiWs.close();
      } catch (e) {}
      geminiWs = null;
    }
  });

  clientWs.on('error', (err) => {
    console.error('[TRACE-WS ERROR]', err.message);
  });
});

server.listen(PORT, '0.0.0.0', () => {
  console.log(`[EXPRESS] AI Agent server listening on http://localhost:${PORT}`);
});
