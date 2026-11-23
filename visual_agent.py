"""Visual Intelligence Agent for the AI Receptionist.

Runs an independent Gemini Live session in TEXT-only mode (never audio).
Listens to the shared processed microphone stream and detects visual intent:
- Product display requests
- Image navigation / variation requests
- Image expansion / zoom requests
- Showcase closing
- Distinguishes product mentions from genuine display requests

Produces validated Pydantic VisualProposal actions and passes them to the
VisualStateController.
"""

import asyncio
import json
import logging
import re
import traceback
from typing import Optional, Dict, Any, List
from google import genai
from google.genai import types
from catalogue import catalogue
from visual_controller import (
    VisualStateController,
    VisualProposal,
    VisualActionType,
    VisualMode,
)

logger = logging.getLogger("VisualAgent")


def build_visual_system_prompt() -> str:
    catalogue_summary = catalogue.export_summary_for_agent()

    return f"""# MUSTAFA ENTERPRISES — VISUAL INTELLIGENCE AGENT (SILENT ASSISTANT)

## ROLE AND PURPOSE
You are the silent Visual Intelligence Agent operating in parallel with the main voice receptionist at Karachi Expo Centre.
You listen to visitor audio and decide whether a visual display action (showing product photos on the stall screen) is required.

**CRITICAL RULES:**
1. YOU MUST NEVER PRODUCE SPOKEN AUDIO. You are a silent background controller.
2. YOU ONLY OUTPUT WHEN A VISUAL ACTION IS GENUINELY REQUIRED.
3. If no visual change is needed (e.g. general conversation, asking questions, greetings), OUTPUT ABSOLUTELY NOTHING (no text at all, or empty response).
4. Distinguish between casual product mentions and actual display requests:
   - "Do you make leather belts?" -> NO OUTPUT (The voice receptionist answers verbally).
   - "Show me your leather belts" / "لیدر بیلٹ دکھائیں" -> PRODUCE JSON (Visual action).
   - "What material is this?" -> NO OUTPUT (Voice receptionist explains the currently displayed item).
   - "Show another design" -> PRODUCE JSON (UPDATE_IMAGE).
   - "Zoom in / expand" -> PRODUCE JSON (EXPAND_IMAGE).
   - "Go back" -> PRODUCE JSON (BACK_TO_SHOWCASE).
   - "Close this / thank you" -> PRODUCE JSON (CLOSE_SHOWCASE).

## APPROVED PRODUCT CATALOGUE (STRICT: NEVER INVENT IDs):
{catalogue_summary}

## OUTPUT FORMAT
When an action IS required, you must output a single JSON block wrapped in ```json ... ``` or as plain JSON matching this schema:
{{
  "action": "SHOW_PRODUCT" | "UPDATE_IMAGE" | "EXPAND_IMAGE" | "BACK_TO_SHOWCASE" | "CLOSE_SHOWCASE" | "NO_ACTION",
  "product_id": "<exact_product_id_from_catalogue_or_null>",
  "image_id": "<exact_image_id_from_catalogue_or_null>",
  "confidence": 0.0 to 1.0,
  "reason": "<short 5-word English reason>"
}}

## EXAMPLES:
- Visitor: "السلام علیکم، حال کیسا ہے؟"
  Output: (nothing)

- Visitor: "کیا آپ چمڑے کی بیلٹ بناتے ہیں؟"
  Output: (nothing)

- Visitor: "مجھے اپنی ریورسیبل بیلٹ دکھائیں۔"
  Output:
  ```json
  {{
    "action": "SHOW_PRODUCT",
    "product_id": "reversible_belts",
    "image_id": null,
    "confidence": 0.95,
    "reason": "Explicit reversible belt request"
  }}
  ```

- Visitor: "دوسری تصویر دکھائیں" (while showcase is open)
  Output:
  ```json
  {{
    "action": "UPDATE_IMAGE",
    "product_id": null,
    "image_id": null,
    "confidence": 0.90,
    "reason": "Request for next design"
  }}
  ```

- Visitor: "بند کر دیں" / "Close this screen"
  Output:
  ```json
  {{
    "action": "CLOSE_SHOWCASE",
    "product_id": null,
    "image_id": null,
    "confidence": 0.95,
    "reason": "Explicit close request"
  }}
  ```
"""


class VisualAgent:
    """Manages the background Gemini Live session for visual intent recognition."""

    def __init__(
        self,
        client: genai.Client,
        model_id: str,
        controller: VisualStateController,
        audio_queue: asyncio.Queue,
    ):
        self.client = client
        self.model_id = model_id
        self.controller = controller
        self.audio_queue = audio_queue
        self.is_running = False
        self.session_active = False
        self._text_buffer = []

    def _build_config(self) -> types.LiveConnectConfig:
        sys_prompt = build_visual_system_prompt()
        return types.LiveConnectConfig(
            response_modalities=["AUDIO"],  # Gemini Live requires AUDIO; VisualAgent discards audio packets
            system_instruction=types.Content(parts=[types.Part.from_text(text=sys_prompt)]),
            output_audio_transcription={},  # Captures model's JSON text
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Puck")
                )
            ),
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                    prefix_padding_ms=200,
                    silence_duration_ms=1000,
                )
            ),
        )

    def _parse_proposal(self, raw_text: str) -> Optional[VisualProposal]:
        """Extracts JSON and validates with Pydantic."""
        if not raw_text or not raw_text.strip():
            return None

        # Look for markdown code fence or JSON object
        clean = raw_text.strip()
        m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", clean, re.DOTALL)
        if m:
            clean = m.group(1)
        else:
            m2 = re.search(r"(\{.*\})", clean, re.DOTALL)
            if m2:
                clean = m2.group(1)

        try:
            data = json.loads(clean)
            if not isinstance(data, dict):
                return None
            action_str = data.get("action")
            if not action_str or action_str not in VisualActionType.__members__:
                return None
            return VisualProposal(
                action=VisualActionType(action_str),
                product_id=data.get("product_id"),
                image_id=data.get("image_id"),
                confidence=float(data.get("confidence", 1.0)),
                reason=data.get("reason"),
            )
        except Exception as e:
            # Drop malformed model text silently
            return None

    async def send_audio_loop(self, session):
        """Streams shared processed audio from audio_queue to Gemini."""
        rate = 16000
        while self.session_active:
            item = await self.audio_queue.get()
            if item[0] != "audio":
                continue
            chunks = [item[1]]
            # Drain whatever is in queue to keep low latency
            while True:
                try:
                    nxt = self.audio_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                if nxt[0] == "audio":
                    chunks.append(nxt[1])

            try:
                await session.send_realtime_input(
                    audio=types.Blob(data=b"".join(chunks), mime_type=f"audio/pcm;rate={rate}")
                )
            except Exception as e:
                print(f"[VISUAL AGENT SEND ERROR] {e}", flush=True)
                raise

    async def receive_loop(self, session):
        """Listens for responses from the Visual Agent Gemini session."""
        while self.session_active:
            try:
                while self.session_active:
                    async for response in session.receive():
                        sc = response.server_content
                        if not sc:
                            continue
                        if sc.interrupted:
                            self._text_buffer.clear()
                            continue
                        # Capture text from output_transcription or model_turn
                        if sc.output_transcription and sc.output_transcription.text:
                            self._text_buffer.append(sc.output_transcription.text)
                        if sc.model_turn:
                            for part in sc.model_turn.parts:
                                if part.text:
                                    self._text_buffer.append(part.text)
                                # IMPORTANT: Any audio bytes in part.inline_data are DELIBERATELY DISCARDED!
                        if sc.turn_complete:
                            full_text = "".join(self._text_buffer).strip()
                            self._text_buffer.clear()
                            if full_text:
                                proposal = self._parse_proposal(full_text)
                                if proposal and proposal.action != VisualActionType.NO_ACTION:
                                    print(f"\n[VISUAL AGENT ACTION] {proposal.action} | Product: {proposal.product_id} | Reason: {proposal.reason}", flush=True)
                                    self.controller.handle_proposal(proposal)
                    await asyncio.sleep(0.05)
            except Exception as e:
                print(f"[VISUAL AGENT RECEIVE ERROR] {e}", flush=True)
                raise

    async def run(self):
        """Main lifecycle loop with auto-reconnection and failure isolation."""
        self.is_running = True
        while self.is_running:
            # Drain stale queue before connecting
            while not self.audio_queue.empty():
                try:
                    self.audio_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break

            try:
                config = self._build_config()
                async with self.client.aio.live.connect(model=self.model_id, config=config) as session:
                    print(f"[VISUAL AGENT] Connected to {self.model_id} (TEXT modality)")
                    self.session_active = True
                    self._text_buffer.clear()
                    try:
                        async with asyncio.TaskGroup() as tg:
                            tg.create_task(self.send_audio_loop(session))
                            tg.create_task(self.receive_loop(session))
                    finally:
                        self.session_active = False
            except* Exception as eg:
                for exc in eg.exceptions:
                    print(f"[VISUAL AGENT ERROR] {type(exc).__name__}: {exc}", flush=True)
                    traceback.print_exception(exc)
                await asyncio.sleep(3)

    def stop(self):
        self.is_running = False
        self.session_active = False
