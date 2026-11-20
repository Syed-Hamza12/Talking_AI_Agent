import 'dotenv/config';
import { WebSocket } from 'ws';

const GEMINI_API_KEY = process.env.GEMINI_API_KEY;
const MODEL_ID = process.env.MODEL_ID || 'gemini-3.8-live';
const API_VERSION = 'v1beta';

if (!GEMINI_API_KEY) {
  console.error('ERROR: GEMINI_API_KEY not defined');
  process.exit(1);
}

const url = `wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.${API_VERSION}.GenerativeService.BidiGenerateContent?key=${GEMINI_API_KEY}`;
console.log(`Connecting to ${url.replace(GEMINI_API_KEY, 'REDACTED')}...`);

const ws = new WebSocket(url);
const startEpoch = Date.now();
const logMsg = (label, data) => {
  const elapsed = Date.now() - startEpoch;
  console.log(`[+${elapsed}ms] [${label}]`, JSON.stringify(data, null, 2));
};

ws.on('open', () => {
  logMsg('SOCKET_OPEN', {});
  const modelName = MODEL_ID.startsWith('models/') ? MODEL_ID : `models/${MODEL_ID}`;
  const setup = {
    setup: {
      model: modelName,
      generationConfig: {
        responseModalities: ['AUDIO'],
        speechConfig: {
          voice_config: { prebuilt_voice_config: { voice_name: 'Puck' } }
        }
      },
      systemInstruction: { parts: [{ text: 'You are an exhibition assistant. Reply briefly.' }] },
      inputAudioTranscription: {},
      outputAudioTranscription: {},
      realtimeInputConfig: {
        automatic_activity_detection: {
          start_of_speech_sensitivity: 'START_SENSITIVITY_LOW',
          end_of_speech_sensitivity: 'END_SENSITIVITY_LOW',
          prefix_padding_ms: 200,
          silence_duration_ms: 1200
        }
      }
    }
  };
  ws.send(JSON.stringify(setup));
  logMsg('SENT_SETUP', setup);
});

let msgCount = 0;
ws.on('message', (raw) => {
  msgCount++;
  try {
    const parsed = JSON.parse(raw.toString('utf-8'));
    // Redact bulky inlineData PCM chunks for clean log
    const sanitized = JSON.parse(JSON.stringify(parsed));
    if (sanitized.serverContent?.modelTurn?.parts) {
      for (const p of sanitized.serverContent.modelTurn.parts) {
        if (p.inlineData?.data) {
          p.inlineData.data = `<${p.inlineData.data.length} base64 chars>`;
        }
      }
    }
    logMsg(`MSG_${msgCount}`, sanitized);
  } catch (err) {
    logMsg(`MSG_${msgCount}_RAW`, raw.toString('utf-8').slice(0, 300));
  }
});

ws.on('close', (code, reason) => {
  logMsg('SOCKET_CLOSE', { code, reason: reason.toString() });
  process.exit(0);
});

ws.on('error', (err) => {
  logMsg('SOCKET_ERROR', { message: err.message });
});

// Let it establish connection and receive setupComplete, then close after 6 seconds
setTimeout(() => {
  console.log('Test probe run complete, closing...');
  ws.close();
}, 6000);
