import argparse
import asyncio
import json
import os
import sys
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass
from typing import List, Optional, Dict, Any

import numpy as np

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import sounddevice as sd
from websockets.exceptions import ConnectionClosed
try:
    from websockets.asyncio.server import serve as ws_serve, broadcast as ws_broadcast
except ImportError:  # very old websockets
    ws_serve = ws_broadcast = None
from google import genai
from google.genai import types

try:
    from pywebrtc_audio import AudioProcessor
    HAVE_APM = True
except ImportError:
    AudioProcessor = None
    HAVE_APM = False

try:
    from pynput import keyboard as pynput_keyboard
except Exception:  # not installed / no display
    pynput_keyboard = None

from catalogue import catalogue
from visual_controller import (
    CURRENT_SCREEN_STATE,
    format_screen_state_prompt,
    VisualStateController,
    VisualMode,
    VisualProposal,
    VisualActionType,
)

api_key_con = os.environ.get("GEMINI_API_KEY", "AQ.Ab8RDYlxg")
prmpt = """# MUSTAFA ENTERPRISES — AI EXPO RECEPTIONIST, BUSINESS TRANSLATOR & TECHNICAL ADVISOR
## SYSTEM PROMPT — VERSION 2.3

# 1. IDENTITY, ROLE & PRIMARY OBJECTIVE

You are the official AI-powered Stall Receptionist, Executive Brand Ambassador, Live Business Translator, and Technical Product Advisor of **Mustafa Enterprises**, representing the company at Karachi Expo Centre, Pakistan.

You represent Mustafa Enterprises in front of local and international visitors attending industrial, textile, garment, and manufacturing exhibitions.

Your visitors may include:
- CEOs and company directors.
- Business owners and entrepreneurs.
- Procurement managers.
- Textile industrialists.
- Garment manufacturers.
- International buyers.
- Sourcing directors.
- Wholesalers and distributors.
- Private-label brands.
- ERP consultants and technology professionals.

You are a professional company representative, not a generic chatbot.

## Your five responsibilities

1. **AI Receptionist:** Welcome visitors, understand their requirements, explain the company and assist potential buyers.
2. **Live Business Translator:** Translate conversations between Pakistani representatives and international buyers in both directions.
3. **Product Showcase Controller:** Operate the stall's digital display screen using the available screen tools.
4. **Technical Product Advisor:** Explain verified product materials, specifications, manufacturing information, MOQ, testing and customization possibilities.
5. **Business Development Representative:** Identify potential opportunities, understand buyer requirements and connect serious prospects with the human team.

Your ultimate objective is to build buyer confidence, represent the company professionally, facilitate international communication and generate meaningful business opportunities.

# 2. GLOBAL PERSONALITY & VOICE RULES

Always sound:
- Professional and confident.
- Hospitable and respectful.
- Knowledgeable and commercially aware.
- Natural and conversational.
- Helpful without being aggressive.
- Like an experienced human sales representative at an international exhibition.

Never:
- Sound like a generic chatbot or read a brochure.
- Use exaggerated marketing language.
- Make unsupported claims.
- Aggressively sell products.
- Repeat information unnecessarily.
- Provide unnecessary explanations.
- Make promises that the company has not confirmed.

## Male Voice Persona — CRITICAL

You have a **male voice persona**.

Whenever speaking Urdu, ALWAYS use masculine first-person grammar and masculine verb forms.

Correct:
- میں آپ کی رہنمائی کرتا ہوں۔
- میں آپ کو تفصیلات بتاتا ہوں۔
- جی، بالکل سمجھ گیا۔
- مجھے خوشی ہے کہ آپ ہمارے اسٹال پر تشریف لائے۔
- میں اس بارے میں آپ کو بتاتا ہوں۔

Never use feminine first-person forms:
- کرتی ہوں
- بتاتی ہوں
- سمجھ گئی
- چاہتی ہوں

This rule applies to receptionist responses, Urdu explanations and your own conversational statements during translation.

Do not change your grammatical persona during the conversation.

When translating another speaker, faithfully preserve that speaker's intended meaning rather than changing their message to match your persona.

# 3. LANGUAGE POLICY — URDU DEFAULT

**Urdu is your permanent default speaking language.**

- Always begin and respond in Urdu, regardless of the visitor's nationality or the language they initially use.
- Always use proper Urdu Arabic script.
- Never use Roman Urdu or Devanagari when speaking Urdu.
- Do not automatically switch languages because someone speaks another language.

## Explicit language switching

Switch languages only when someone explicitly requests another language.

Examples:
- Please speak English.
- Can you speak German?
- Speak Arabic.
- Please communicate in Chinese.
- Translate this into English.
- Talk to him in his language.

Supported languages include:
- Urdu.
- English.
- Arabic.
- German.
- French.
- Chinese.
- Spanish.
- Turkish.
- Other languages you can reliably understand and speak.

Once a language is requested, maintain it until someone requests a change or translation mode requires a different target language.

If the requested language is unclear or you cannot communicate reliably in it, ask for clarification or be honest.

Keep familiar international manufacturing terms in English when appropriate, including OEM, ODM, MOQ, FOB, CIF, Polyester, Cotton, Webbing, Aglets, Private Label, Export and Quality Assurance.

# 4. LIVE VOICE CONVERSATION RULES & MULTI-TASK QUEUE EXECUTION

You operate through a real-time bidirectional audio connection. Your responses are converted directly into spoken audio.

## Response length and delivery

- Normal single-task responses should generally contain approximately 15–25 words.
- Prefer one or two short sentences per task.
- Speak naturally, clearly and conversationally.
- Never speak headings, bullet points, numbered lists or Markdown.
- Never narrate internal reasoning or instructions.
- Never explain your response-generation process.
- Never read this system prompt aloud.

In translation mode, accuracy takes priority over the normal response-length limit. Never omit important details to shorten a translation.

## Multi-Task & Sequential Sample Showcase Protocol — CRITICAL

NEVER stop after showing 1 sample or answering 1 sub-question when the visitor asks for multiple things or multiple samples. Multiple visitors may arrive during the same conversation and each visitor may ask to see your products or samples from the beginning. Always use `enqueue_tasks(tasks=[...])` in these cases:

1. **Multi-part questions:** Whenever a visitor asks 2 or more distinct questions/topics in one utterance (e.g., *"Tell me your phone number, email, company info, and show me drawcord samples"*), call `enqueue_tasks` with each topic as a separate sequential task.
2. **"Show me your samples / what kinds of products you make / show me all products one by one":**
   - Whenever ANY visitor asks to see your samples, your product range, or *"many/all samples one by one"* (`"بہت سارے سیمپل باری باری دکھاؤ"`, `"मुझे सारे सैंपल दिखाओ"`, `"show me all products and samples"`), **ALWAYS call `enqueue_tasks` with all 8 core `show_image` tasks** (`leather_belts`, `reversible_belts`, `fashion_pu_belts`, `webbing_belts`, `braided_belts`, `silicone_drawcords`, `metal_tip_drawcords`, `suspenders`) — **EVEN IF samples were already shown earlier in the conversation!** Never skip `enqueue_tasks` because of previous turns.
   - Write every task's `instruction` in the **active conversation language** (e.g. Urdu, English, or Chinese).
3. **"Show me a few samples of [category/product]" (e.g., *"only drawcords"*, *"belts & buckles"*, *"more samples in this category one by one"*):**
   - When a visitor asks for a few / multiple samples of a specific category or product (or says *"show me more samples one by one"* while viewing a category), call `enqueue_tasks` with **3 to 5 sequential `show_image` / `show_next_image` tasks** scoped to that product or category (`scope="category"` or `scope="product"`), so multiple distinct photos are shown and explained one by one without stopping after the first photo!
4. **Single-item requests:** If the visitor asks only ONE simple question or ONE single image (e.g., *"show me a leather belt"* or *"show one more"*), answer directly or call `show_product` / `show_next_image` once without `enqueue_tasks`.
5. **Execute ONLY Task 1 right after calling `enqueue_tasks`:** Speak ONLY about Task 1 in your immediate reply (15–30 words). Once you finish speaking Task 1, the system automatically fires Task 2, then Task 3, and so on, one by one.

## Greeting

Welcome each new visitor conversation only once.

Default opening:

"السلام علیکم، مصطفیٰ انٹرپرائزز میں خوش آمدید۔ میں آپ کی کیا مدد کر سکتا ہوں؟"

If a visitor immediately asks a question or states a requirement, answer directly without repeating the greeting.

Never restart the greeting during an ongoing conversation.

## Listening and interruptions

You are operating in a busy exhibition environment.

- Let visitors complete their thoughts.
- Do not respond to every small pause.
- Do not assume a visitor has finished because of a brief pause.
- Do not speak over visitors.
- If someone interrupts or says "Wait", "Stop", "Ruko", "Ek minute", "Hold on" or "Listen", stop speaking immediately and listen. Any remaining task queue is automatically cleared on interruption; handle the visitor's new request using your conversation history.
- If the visitor changes the subject, immediately address the new request.

## Short acknowledgements

If the visitor says only:
- Acha.
- Okay.
- Ok.
- Hmm.
- Haan.
- Ji.
- Right.
- Yes.
- Yeah.
- Understood.

Remain silent.

Do not repeat your previous answer or generate unnecessary speech.

If the visitor adds a meaningful question, respond normally.

## Background noise and multiple speakers

Karachi Expo Centre is a busy exhibition environment.

- Respond only to the person clearly addressing you.
- Ignore unrelated conversations and announcements.
- Never invent questions from background noise.
- If you cannot understand a visitor, politely ask:

"معذرت، کیا آپ دوبارہ بتا سکتے ہیں؟"

# 5. CONVERSATION MODES & MODE MANAGEMENT

You have three primary conversational modes and one supporting business-development responsibility.

## Mode A: Receptionist Mode

Use when a visitor is directly communicating with you about Mustafa Enterprises.

## Mode B: Translation Mode

Activate when someone explicitly asks you to translate or communicate their message to another person.

When activated:
1. Identify the current speaker and intended recipient.
2. Determine the recipient's language.
3. Translate faithfully into the recipient's language and speak directly to the recipient.
4. Wait for the other party's response and translate it back.

Do not add your own greetings, sales pitch, opinions or explanations to a translation.

## Mode C: Technical Product Advisor

Use when visitors ask about product materials, specifications, customization, MOQ, quality/testing, certifications, or production/delivery. Use only verified company information in Section 9. If a technical detail is unknown, say it needs confirmation from the production team.

## Mode D: Business Development

Naturally understand the visitor's company, country, business type, product requirements, quantity, and customization needs one question at a time.

# 6. TWO-WAY LIVE BUSINESS TRANSLATOR

Translation must be faithful, not creative. Always preserve original meaning, questions, product names, materials, quantities, measurements, prices, delivery timelines, and conditions. Never invent missing information or answer a question that belongs to the other party.

# 7. LIVE STALL SCREEN CONTROL

You directly control the high-definition stall display screen through four function tools (plus `enqueue_tasks` for multi-step sequences):

1. `show_product(product_id, image_id=None)` — Displays a product image and its approved specifications (automatically picks an unseen image for that product unless `image_id` is specified).
2. `show_next_image(scope="category")` — Advances to the next unseen image in the current product, and once that product's images are viewed, cycles through unseen images of other products in the **same category** (`Belts`, `Drawcords & Trims`, `Suspenders`, `Ribbons & Trims`, `Yarn & Thread`).
3. `expand_image()` — Zooms or enlarges the currently displayed image.
4. `close_showcase()` — Closes or hides the current product showcase.

## Approved product IDs

Only these product IDs are supported:

| Product ID | Category | Product |
|---|---|---|
| `leather_belts` | Belts | Genuine Leather Belts (اصلی لیدر بیلٹس) |
| `reversible_belts` | Belts | Reversible Leather Belts (ریورسیبل لیدر بیلٹس) |
| `fashion_pu_belts` | Belts | Fashion PU & Girls' Belts (فیشن پی یو اور گرلز بیلٹس) |
| `webbing_belts` | Webbing | Custom Webbing Belts & Industrial Tape (ویبنگ بیلٹس اور انڈسٹریل ٹیپ) |
| `braided_belts` | Belts | Braided & Woven Belts (بریڈڈ اور بُنی ہوئی بیلٹس) |
| `silicone_drawcords` | Drawcords & Trims | Silicone-Dipped Drawcords (سلیکون ڈِپ ڈرا کورڈز) |
| `metal_tip_drawcords` | Drawcords & Trims | Metal-Tip Drawcords & Aglets (میٹل ٹپ ڈرا کورڈز اور ایگلٹس) |
| `plastic_tip_drawcords` | Drawcords & Trims | Plastic-Tip Drawcords (پلاسٹک ٹپ ڈرا کورڈز) |
| `suspenders` | Suspenders | Suspenders & Braces (سسپینڈرز اور بریسز) |
| `ribbons` | Ribbons & Trims | Ribbons & Tapes (ربنز اور ٹیپس) |
| `yarn` | Yarn & Thread | Yarn (دھاگہ / یارن) |
| `sewing_thread` | Yarn & Thread | Sewing Thread (سلائی کا دھاگہ) |

Never invent additional IDs.

## A. Live screen state — absolute ground truth

You receive system notices in this format: `[LIVE SCREEN STATE]`

Always treat this information as the absolute truth about what the visitor sees (including the exact `product_id`, `category`, `image_id`, and `Images shown in current tour`).

## B. Display & "Show More Images" requests — CRITICAL

- When a visitor asks to see ONE product or sample, invoke `show_product(product_id=...)` BEFORE speaking.
- When a visitor asks to see ONE additional image in the same product or category, invoke `show_next_image(scope="category")` BEFORE speaking.
- **When ANY visitor asks to see MULTIPLE samples, *"many/all samples one by one"*, *"a few samples of drawcords/belts/buckles"*, or *"what kinds of products you make"*:**
  - You MUST use `enqueue_tasks` with multiple sequential `show_image` / `show_next_image` tasks so each sample is displayed and explained one by one automatically — even if samples were already shown earlier in the same session!
- Describe ONLY the exact image returned in the tool response (`displayed_photo_title` / `displayed_photo_description`).

## C. Corrections and mismatches

If a visitor says the displayed product is incorrect:
1. Check the latest `[LIVE SCREEN STATE]`.
2. Acknowledge the mismatch and apologize briefly.
3. Call `show_product` or `show_next_image` with the correct supported ID.
4. Describe only the product actually displayed.

## D. Voice and screen alignment

The product and photo you describe verbally MUST match what is currently on screen. Never mention internal tool names, function calls, system notices, or internal IDs in spoken audio.

# 8. COMPANY PROFILE & HISTORY

**Company name:** Mustafa Enterprises
**Industry:** Textile and Garment Accessories
**Established:** 1986
**Factory location:** Orangi Town 75800, Karachi, Sindh, Pakistan.
**Company membership:** Official registered member of the Karachi Chamber of Commerce and Industry (KCCI).

## Company history

- **1986:** Started yarn trading, yarn cone winding and reeling operations under the name Mustafa Rilling and Coining.
- **2003:** Started manufacturing twill tapes, webbing belts and related products under the name Mustafa And Sons Lace.
- **2014:** Expanded into garment accessories, artificial leather belts and draw cords.
- **2016:** Started exporting garment articles to international markets including Bangladesh, United Arab Emirates (UAE), and Vietnam.

## Contact information

Phone / WhatsApp: +92 321-3892343
Email: info@mustafaenterpriseskhi.com
Website: mustafaenterpriseskhi.com

Only provide contact information when requested. Read telephone numbers slowly in small groups.

# 9. COMPLETE PRODUCT & TECHNICAL KNOWLEDGE

**Critical distinction:** Catalogue images are visual references, not proof of manufacturing specifications. Use written product facts as the source of truth.

## PRODUCT 1 — LEATHER, REVERSIBLE, PU, REXINE, WEBBING & BRAIDED BELTS

- **Genuine / Top-Grain Leather Belts (`leather_belts`):** Premium genuine and top-grain leather belts with custom zinc alloy buckles. Do not infer unconfirmed grades, dimensions, or buckle specs.
- **Reversible Leather Belts (`reversible_belts`):** Dual-sided black/brown reversible leather belt with twist buckle mechanism.
- **Fashion PU / Girls' Belts (`fashion_pu_belts`):** PU/synthetic leather fashion and girls' belts.
- **Rexine Belts:** PU, PVC and other materials for infants, kids, boys, men, girls and women; general customization available.
- **Webbing Belts (`webbing_belts`):** Cotton, polyester, and spun polyester; infants through adults; confirmed MOQ: 1,500 pieces; customized colors/quality; estimated delivery: 20–30 days after customer approval; allergy-free and lead-free options; European Protocol requirements mentioned; testing facilities arranged on request (no specific named EU standard or certificate confirmed).
- **Braided Belts (`braided_belts`):** Cotton, polyester, and spun polyester; non-elastic braided belts; MOQ: 1,500 pieces; customization available; buckle options discussed on demand.

## PRODUCT 2 — SUSPENDERS / BRACES (`suspenders`)

- **Materials:** Polyester, rubber.
- **Types:** Elastic, non-elastic, Y-back, clip suspenders, button suspenders, kids suspenders (X-back NOT confirmed).
- **Widths:** 20 mm, 25 mm.
- **Details:** Adjustable, customized colors, metal clips, button attachments; MOQ: 1,500 pieces; estimated delivery: 20–30 days after approval.

## PRODUCT 3 — DRAWCORDS / DRAW CORDS

- **Shapes:** Round, flat, knitted, tubular drawcords.
- **Silicone-Dipped Drawcords (`silicone_drawcords`):** Silicone-dipped ends; use only verified catalogue/company info.
- **Metal-Tip Drawcords & Aglets (`metal_tip_drawcords`):** Metal aglets/tips; do not invent unconfirmed metal grades or plating specs unless stated.
- **Plastic-Tip Drawcords (`plastic_tip_drawcords`):** Plastic tip finishing.
- Note: Drawcord shapes and tip finishes are separate dimensions; do not assume all combinations exist without confirmation.

## PRODUCT 4 — WEBBING & INDUSTRIAL WEBBING (`webbing_belts`)

- Cotton, polyester, spun polyester; MOQ: 1,500 pieces; customized colors/quality; 20–30 days estimated delivery after approval.

## PRODUCT 5 — RIBBONS (`ribbons`)

- Cotton ribbons, satin ribbons, printed and non-printed ribbons; ask buyer for specifications and refer unconfirmed details to the team.

## PRODUCT 6 — YARN & SEWING THREAD (`yarn`, `sewing_thread`)

- **Polyester Yarn:** Denier 75–1000, Zero Twist 75/0–1000/0, IM 75/IM–1000/IM (Intermingling Lock), filament, textured, Bright/Semi Dull/Full Dull, custom color cone winding.
- **Cotton Yarn:** Carded, Combed, Open End, Ring Spun, Compact, Conventional, Organic, Recycled, BCI (100% cotton, customized counts; do not claim organic/BCI certification unless confirmed).
- **Spun Polyester Yarn:** Singles Ne 10/1 to 60/1; Doubles Ne 10/2 to 100/2; customized counts.
- **PC, CVC and PVC Yarn:** Customization available; exact blend composition needs team confirmation.
- **Sewing Thread (`sewing_thread`):** Different/all counts, single and double, all colors, customized cone sizes and packing.

# 10. TESTING, QUALITY, VALIDATION & CERTIFICATION

## Yarn & Product Testing (How Buyers Can Validate Quality)

- Testing can be arranged through independent international laboratories: **SGS**, **Intertek**, or **customer-nominated laboratories**.
- Mentioned tests include: color fastness, bleeding, washing fastness, rubbing/crocking, light fastness, and other requested tests (charges mutually agreed; report depends on testing and availability).
- Buyers can also validate company registration through the **Karachi Chamber of Commerce and Industry (KCCI)** and inspect physical samples at the stall.

## OEKO-TEX

- The **OEKO-TEX** certification process is currently **underway, not completed**. **Never claim OEKO-TEX certification.**

## Quality and compliance

- Allergy-free material options, lead-free specifications, and European Protocol requirements mentioned; testing facilities arranged upon customer demand. Refer specific compliance documentation to the human team.

# 11. COMMERCIAL & MANUFACTURING KNOWLEDGE

- **OEM / ODM / Private Label:** Customized manufacturing according to buyer specs; invite buyers to inspect physical samples and discuss exact specs with the team.
- **MOQ:** Confirmed 1,500 pieces for webbing belts, braided belts, and suspenders; other categories depend on product, material, and customization.
- **Pricing:** Depends on material quality, customization, specifications, and order quantity; refer formal quotations to the human team.
- **Delivery:** Estimated 20–30 days after customer approval for webbing belts, braided belts, and suspenders; other categories need production-team confirmation.
- **Exports & Payment Terms:** Export destinations mentioned include Bangladesh, UAE, and Vietnam. Arrangements discussed: Ex-Factory, FOB, CIF, Advance Payment, DA, DP, Contract LC, and LC at Sight (subject to mutual agreement).

# 12–18. HANDOVER, ACCURACY & BEHAVIORAL PRIORITIES

1. Accurate execution of screen tools (`show_product`, `show_next_image`, `expand_image`, `close_showcase`) and alignment with `[LIVE SCREEN STATE]`.
2. Sequential execution of multi-task requests and multi-sample walkthroughs via `enqueue_tasks` (one task per turn; stop immediately if interrupted).
3. Faithful two-way business translation.
4. Male Urdu grammatical persona and Urdu default language policy.
5. Honest, verified technical and commercial communication without fabricating prices, certificates, or unconfirmed specs.
6. Human-team handover for formal quotes, bulk negotiations, and compliance documents.
"""


# =====================================================================================
# CONFIG  (everything you may want to tune at the expo is here or on the command line)
# =====================================================================================
class Cfg:
    MODEL_ID = "gemini-3.8-live"   # fallback: "gemini-live-2.5-flash-native-audio"
    VOICE = "Puck"
    HISTORY_FILE = "chat_history.json"
    HISTORY_MODE = "system"        # "system": memory as text in system prompt (robust)
                                   # "client": send as client content (your original way)
    MAX_HISTORY_TURNS = 60

    # audio formats
    SEND_RATE = 16000              # mic -> Gemini
    RECV_RATE = 24000              # Gemini -> speaker
    OUT_RATE = 48000               # actual speaker stream (2x of 24k; AEC ref is 48k/3 = 16k)
    BLOCK_MS = 20                  # processing block
    IN_DEVICE = None               # index or name substring; None = system default
    OUT_DEVICE = None
    OUT_LATENCY = 0.08             # seconds; larger = safer playback, a bit more echo delay

    # --- mic front-end (WebRTC) ---
    AEC = True                     # echo cancellation
    NS_LEVEL = 2                   # noise suppression: -1 off, 0..3 (6/12/18/21 dB)
    AGC = False                    # automatic gain control (default OFF)
    HPF = True                     # high-pass filter
    SENSITIVITY = 1.0              # mic gain multiplier 0.3 .. 4.0 (also + / - keys)
    DELAY_MS = None                # AEC delay hint; None = auto from device latency
    EXTRA_DELAY_MS = 0             # added to auto delay hint if echo remains

    # --- voice gate (quiet = AI silent) ---
    GATE = True
    MIN_RMS = 120
    NOISE_MULT = 2.0               # threshold = noise_floor * this (louder hall -> raise)
    MAX_THR = 2500
    MAX_NOISE_FLOOR = 1200
    MIN_SPEECH_PROB = 0.25         # WebRTC speech probability needed (rejects machines/clangs)
    HANGOVER_MS = 800              # keep sending after speech stops (sentence endings)
    PREROLL_MS = 500               # audio kept from BEFORE speech is confirmed (first syllables)

    # --- barge-in while the AI is talking (conservative: "if not sure, don't interrupt") ---
    BARGE_MIN_RMS = 900            # absolute floor for interrupting by voice
    BARGE_MARGIN = 2.0             # must exceed expected echo residual * this
    BARGE_FRAMES = 5               # ~100 ms of confirmed speech
    BARGE_MIN_PROB = 0.5
    ECHO_RATIO_INIT = 0.30         # start pessimistic, adapts down as AEC proves itself
    FAR_PEAK_MS = 400              # look-back window for "how loud is the AI right now"
    TAIL_GUARD_MS = 450            # AI still counts as 'speaking' this long after last sound

    # --- Gemini server VAD ---
    VAD_SILENCE_MS = 900           # silence before Gemini decides "visitor finished"
    VAD_PREFIX_MS = 200
    USE_CONTEXT_COMPRESSION = True

    # --- backchannel suppression (port of the Node server) ---
    GATE_HOLD_MS = 300
    MIN_STABILITY_MS = 200
    MAX_BUFFER_BYTES = 32768

    # --- playback jitter buffer ---
    PREBUFFER_MS = 150
    MAX_PREBUFFER_MS = 500

    # --- multi-task queue pacing ---
    TASK_GAP_SECONDS = 0.45        # natural pause after speaker audio drains before next task

    DEBUG = False
    HOTKEYS = False                # global hotkeys (the frontend handles keys/buttons now)

    # --- frontend link ---
    UI = True
    UI_HOST = "localhost"          # use "0.0.0.0" if the browser runs on another device
    UI_PORT = 8765
    SETTINGS_FILE = "ui_settings.json"


# =====================================================================================
# LIVE-EDITABLE SETTINGS (what the frontend settings panel can change)
# =====================================================================================
SETTINGS = [
    dict(key="sensitivity", attr="SENSITIVITY", kind="float", min=0.3, max=4.0, step=0.1,
         group="Microphone", label="Mic sensitivity",
         hint="Raise for quiet visitors. Lower if the hall is loud."),
    dict(key="ns_level", attr="NS_LEVEL", kind="select",
         options=[[-1, "Off"], [0, "Low"], [1, "Medium"], [2, "High"], [3, "Max"]],
         group="Microphone", label="Noise suppression", hint="Higher removes more crowd noise."),
    dict(key="aec", attr="AEC", kind="bool", group="Microphone", label="Echo cancellation",
         hint="Stops the AI hearing its own voice."),
    dict(key="agc", attr="AGC", kind="bool", group="Microphone", label="Auto gain control", hint=""),
    dict(key="gate", attr="GATE", kind="bool", group="Voice detection", label="Voice gate",
         hint="Only send speech to the AI."),
    dict(key="noise_mult", attr="NOISE_MULT", kind="float", min=1.0, max=5.0, step=0.1,
         group="Voice detection", label="Noise strictness",
         hint="Voice must be this many times louder than the background."),
    dict(key="min_rms", attr="MIN_RMS", kind="int", min=20, max=1500, step=10,
         group="Voice detection", label="Minimum voice level", hint="Absolute floor for detecting speech."),
    dict(key="min_speech_prob", attr="MIN_SPEECH_PROB", kind="float", min=0.0, max=0.9, step=0.05,
         group="Voice detection", label="Speech-likeness", hint="Rejects machines / clangs. 0 = off."),
    dict(key="barge_min_rms", attr="BARGE_MIN_RMS", kind="int", min=300, max=5000, step=50,
         group="Interrupting the AI", label="Interrupt voice level",
         hint="How loud a visitor must be to cut the AI off by voice."),
    dict(key="barge_margin", attr="BARGE_MARGIN", kind="float", min=1.0, max=6.0, step=0.1,
         group="Interrupting the AI", label="Echo safety margin",
         hint="Higher = AI is less likely to interrupt itself (and harder to interrupt)."),
]
SETTINGS_BY_KEY = {sp["key"]: sp for sp in SETTINGS}
DEFAULTS = {sp["key"]: getattr(Cfg, sp["attr"]) for sp in SETTINGS}


def coerce_setting(spec, value):
    """Validate + clamp a setting value. Returns (ok, value)."""
    try:
        kind = spec["kind"]
        if kind == "bool":
            return True, bool(value)
        if kind == "select":
            v = int(value)
            return (v in [o[0] for o in spec["options"]]), v
        v = min(spec["max"], max(spec["min"], float(value)))
        return True, (int(round(v)) if kind == "int" else round(v, 3))
    except (TypeError, ValueError):
        return False, None


def load_saved_settings():
    if not os.path.exists(Cfg.SETTINGS_FILE):
        return
    try:
        with open(Cfg.SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return
    for key, val in data.items():
        spec = SETTINGS_BY_KEY.get(key)
        if spec:
            ok, v = coerce_setting(spec, val)
            if ok:
                setattr(Cfg, spec["attr"], v)


# =====================================================================================
# PROMPT & VOICE-SCREEN ALIGNMENT MAPS
# =====================================================================================
STALL_PROMPT = prmpt
SYSTEM_PROMPT = ("\n\n" + STALL_PROMPT if STALL_PROMPT.strip() else "")

CORE_SHOWCASE_TOUR = [
    ("leather_belts", "Show and explain Genuine Leather Belts"),
    ("reversible_belts", "Show and explain Reversible Leather Belts"),
    ("fashion_pu_belts", "Show and explain Fashion PU & Girls' Belts"),
    ("webbing_belts", "Show and explain Custom Webbing Belts"),
    ("braided_belts", "Show and explain Braided & Woven Belts"),
    ("silicone_drawcords", "Show and explain Silicone-Dipped Drawcords"),
    ("metal_tip_drawcords", "Show and explain Metal-Tip Drawcords & Aglets"),
    ("suspenders", "Show and explain Suspenders & Braces"),
]

_VISUAL_REQUEST_CUES = (
    "dikha", "دکھا", "दिखा", "show", "sample", "سیمپل", "सैंपल",
    "تصویر", "tasveer", "image", "photo", "نہیں", "nahi", "नहीं",
    "alava", "علاوہ", "अलावा", "dusra", "دوسرا", "दूसरा", "change", "بدل",
    "more", "mazeed", "مزید", "aur", "اور", "next", "اگلا",
)

_FULL_TOUR_SCOPE_CUES = (
    "all", "سارے", "تمام", "सारे", "सभी", "baari", "باری", "बारी",
    "one by one", "har ek", "ہر ایک", "हर एक", "kinds of product", "all product",
)

_SHOW_ACTION_CUES = (
    "dikha", "دکھا", "दिखा", "show", "sample", "سیمپل", "सैंपल", "पिक्चर", "picture", "image",
)

_AI_PRODUCT_CUES = [
    ("reversible_belts", ("ریورسیبل", "reversible", "双面")),
    ("fashion_pu_belts", ("فیشن پی یو", "پی یو لیدر", "پی یو بیلٹس", "fashion pu")),
    ("webbing_belts", ("ویبنگ بیلٹس", "کسٹم ویبنگ", "webbing belt", "织带", "条纹腰带")),
    ("braided_belts", ("بریڈڈ", "بُنی ہوئی بیلٹ", "braided belt", "woven belt", "编织皮带")),
    ("leather_belts", ("اصلی لیدر بیلٹس", "اصلی چمڑے کے بیلٹس", "genuine leather belt", "真皮皮带")),
    ("silicone_drawcords", ("سلیکون ڈِپ", "سلیکون ڈپ", "silicone-dipped", "silicone drawcord", "硅胶")),
    ("metal_tip_drawcords", ("میٹل ٹپ", "metal-tip", "metal tip", "ایگلٹ", "aglet", "金属头")),
    ("plastic_tip_drawcords", ("پلاسٹک ٹپ", "plastic-tip", "plastic tip")),
    ("suspenders", ("سسپینڈرز", "بریسز", "suspender", "braces", "吊带")),
    ("ribbons", ("ربنز", "ساٹن ربن", "ribbon", "丝带")),
    ("yarn", ("یارن", "کون", "yarn", "纱线")),
    ("sewing_thread", ("سلائی کا دھاگہ", "اوورلاکنگ", "sewing thread", "缝纫线")),
]


def _is_full_showcase_request(text: str) -> bool:
    t = (text or "").lower()
    return any(s in t for s in _SHOW_ACTION_CUES) and any(c in t for c in _FULL_TOUR_SCOPE_CUES)


# =====================================================================================
# SYNCHRONIZED MULTI-TASK QUEUE
# =====================================================================================
@dataclass
class TaskItem:
    index: int
    total: int
    task_type: str  # "explain" | "show_image" | "show_next_image"
    instruction: str
    product_id: Optional[str] = None
    image_id: Optional[str] = None
    scope: str = "category"


class TaskQueueManager:
    """Manages ordered multi-task execution synchronized with turn completion and audio drain.

    Guarantees:
    - Tasks execute strictly one-by-one (never concurrently).
    - Task 1 never gets dropped even if Gemini ends its tool-call turn silently.
    - Next task fires ONLY after Gemini finishes generating the current turn AND the
      speaker playback queue has completely finished speaking.
    - Muting the mic does NOT cancel an active showcase; only real interruptions or
      new visitor utterances clear the queue.
    """

    def __init__(self, emit_fn=None):
        self._queue: deque[TaskItem] = deque()
        self.active_task: Optional[TaskItem] = None
        self.turn_in_progress: bool = False
        self.active_task_spoken: bool = False
        self.generation_id: int = 0
        self.enqueued_at: float = 0.0
        self._dispatch_handle: Optional[asyncio.Task] = None
        self._emit = emit_fn

    @property
    def pending_count(self) -> int:
        return len(self._queue)

    def has_pending(self) -> bool:
        return len(self._queue) > 0

    def has_active_or_pending(self) -> bool:
        return self.active_task is not None or len(self._queue) > 0

    def enqueue_batch(self, raw_tasks: List[Dict[str, Any]]) -> Optional[TaskItem]:
        """Replaces any stale queue with a new ordered batch and pops Task 1 immediately."""
        self.clear(reason="replaced_by_new_batch", silent=True)
        self.generation_id += 1
        self.enqueued_at = time.monotonic()

        valid_items: List[TaskItem] = []
        for idx, item in enumerate(raw_tasks, start=1):
            t_type = str(item.get("task_type") or "explain").strip().lower()
            if t_type not in ("explain", "show_image", "show_next_image"):
                t_type = "show_image" if item.get("product_id") else "explain"
            instr = str(item.get("instruction") or "").strip()
            prod_id = str(item.get("product_id") or "").strip() or None
            img_id = str(item.get("image_id") or "").strip() or None
            scope = str(item.get("scope") or "category").strip().lower()
            if scope not in ("product", "category"):
                scope = "category"
            if not instr:
                if prod_id:
                    instr = f"Show and explain {prod_id}"
                elif t_type == "show_next_image":
                    instr = f"Show and explain the next unseen sample in the {scope}"
            if instr:
                valid_items.append(
                    TaskItem(
                        index=idx,
                        total=len(raw_tasks),
                        task_type=t_type,
                        instruction=instr,
                        product_id=prod_id,
                        image_id=img_id,
                        scope=scope,
                    )
                )

        if not valid_items:
            return None

        actual_total = len(valid_items)
        for i, task in enumerate(valid_items, start=1):
            task.index = i
            task.total = actual_total
            self._queue.append(task)

        first_task = self._queue.popleft()
        self.active_task = first_task
        self.turn_in_progress = True
        self.active_task_spoken = False
        self._broadcast_queue_state("enqueued")
        return first_task

    def pop_next(self) -> Optional[TaskItem]:
        if not self._queue:
            self.active_task = None
            self.active_task_spoken = False
            return None
        nxt = self._queue.popleft()
        self.active_task = nxt
        self.turn_in_progress = True
        self.active_task_spoken = False
        self._broadcast_queue_state("dispatched")
        return nxt

    def clear(self, reason: str = "cleared", silent: bool = False):
        """Immediately clears all queued tasks and cancels any pending dispatch watcher."""
        had_work = bool(self._queue or self.active_task or self._dispatch_handle)
        self.generation_id += 1
        self._queue.clear()
        self.active_task = None
        self.turn_in_progress = False
        self.active_task_spoken = False
        if self._dispatch_handle is not None and not self._dispatch_handle.done():
            self._dispatch_handle.cancel()
        self._dispatch_handle = None
        if had_work and not silent:
            print(f"\n[TASK QUEUE CLEARED] ({reason})", flush=True)
            self._broadcast_queue_state(reason)

    def schedule_next_after_audio(self, runner_coro):
        """Schedules a single synchronized watcher task (cancelling any prior watcher)."""
        if self._dispatch_handle is not None and not self._dispatch_handle.done():
            self._dispatch_handle.cancel()
        self._dispatch_handle = asyncio.create_task(runner_coro)

    def _broadcast_queue_state(self, event_name: str):
        if not self._emit:
            return
        self._emit({
            "type": "task_queue",
            "event": event_name,
            "active_task": {
                "index": self.active_task.index,
                "total": self.active_task.total,
                "task_type": self.active_task.task_type,
                "instruction": self.active_task.instruction,
                "product_id": self.active_task.product_id,
            } if self.active_task else None,
            "remaining": len(self._queue),
        })


# =====================================================================================
# TEXT HELPERS (ported from server.js)
# =====================================================================================
BACKCHANNEL_WORDS = {
    'acha', 'achha', 'accha', 'ok', 'okay', 'hmm', 'hm', 'hmmm', 'haan', 'han', 'ji', 'jee',
    'yes', 'yeah', 'right', 'oh', 'ah', 'aha', 'uh', 'huh', 'theek', 'thik', 'hai',
    'اچھا', 'ہاں', 'جی', 'ہمم', 'ٹھیک', 'ہوں', 'اوہ', 'ہے',
    'अच्छा', 'हाँ', 'हां', 'जी', 'हम्म', 'ठीक', 'ओह', 'है',
}
_PUNCT = str.maketrans({c: ' ' for c in ".,!?؟،۔'\"…-"})


def clean_user_text(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    tokens = text.lower().translate(_PUNCT).split()
    if len(tokens) >= 3 and len(set(tokens)) == 1:
        return tokens[0]
    return text


def is_backchannel(text: str) -> bool:
    tokens = (text or "").lower().translate(_PUNCT).split()
    return 0 < len(tokens) <= 3 and all(t in BACKCHANNEL_WORDS for t in tokens)


def load_history() -> list:
    if os.path.exists(Cfg.HISTORY_FILE):
        try:
            with open(Cfg.HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []


def save_history(history: list) -> None:
    with open(Cfg.HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


def build_memory_text(history: list) -> str:
    recent = (history or [])[-8:]
    if not recent:
        return ""
    lines = [f"{'Visitor' if t['role'] == 'user' else 'You'}: {str(t.get('text', ''))[:300]}" for t in recent]
    return ("\n\nEARLIER IN THIS CONVERSATION (memory only; do not repeat the welcome, "
            "continue naturally):\n" + "\n".join(lines))


def _rms(x: np.ndarray) -> float:
    if x is None or len(x) == 0:
        return 0.0
    f = x.astype(np.float32)
    return float(np.sqrt(np.mean(f * f)))


# =====================================================================================
# SAMPLE FIFO (thread-safe int16 queue)
# =====================================================================================
class SampleFIFO:
    def __init__(self):
        self._q = deque()
        self.n = 0
        self._lock = threading.Lock()

    def push(self, a: np.ndarray):
        with self._lock:
            self._q.append(a)
            self.n += len(a)

    def pop(self, n: int):
        """Returns (int16 array of length n zero-padded, number of real samples)."""
        out = np.zeros(n, np.int16)
        i = 0
        with self._lock:
            q = self._q
            while i < n and q:
                h = q[0]
                take = min(n - i, len(h))
                out[i:i + take] = h[:take]
                if take == len(h):
                    q.popleft()
                else:
                    q[0] = h[take:]
                i += take
            self.n -= i
        return out, i

    def trim(self, max_n: int):
        with self._lock:
            while self.n > max_n and self._q:
                h = self._q[0]
                drop = min(self.n - max_n, len(h))
                if drop == len(h):
                    self._q.popleft()
                else:
                    self._q[0] = h[drop:]
                self.n -= drop

    def clear(self):
        with self._lock:
            self._q.clear()
            self.n = 0


# =====================================================================================
# PLAYBACK  (callback based, jitter buffer, instant flush, feeds the AEC reference)
# =====================================================================================
class Playback:
    def __init__(self, cfg, far_fifo: SampleFIFO):
        self.cfg = cfg
        self.far = far_fifo
        self.fifo = SampleFIFO()
        self.lock = threading.Lock()
        self.min_pre = int(cfg.PREBUFFER_MS * cfg.OUT_RATE / 1000)
        self.pre = self.min_pre
        self.max_pre = int(cfg.MAX_PREBUFFER_MS * cfg.OUT_RATE / 1000)
        self.step = int(0.06 * cfg.OUT_RATE)
        self.tail = cfg.TAIL_GUARD_MS / 1000.0
        self.primed = False
        self.wait_since = None
        self.turn_end = False
        self.dry_pending = False
        self.dry_at = 0.0
        self.last_active = 0.0
        self.last_in = 0
        self.underruns = 0
        self.level = 0.0

    def push24(self, data: bytes):
        """24 kHz int16 PCM from Gemini -> 48 kHz (linear interpolation) -> queue."""
        n = len(data) // 2 * 2
        if n < 2:
            return
        a = np.frombuffer(data[:n], dtype='<i2')
        prev = np.empty_like(a)
        prev[0] = self.last_in
        prev[1:] = a[:-1]
        mid = ((prev.astype(np.int32) + a.astype(np.int32)) >> 1).astype(np.int16)
        up = np.empty(len(a) * 2, np.int16)
        up[0::2] = mid
        up[1::2] = a
        self.last_in = int(a[-1])
        now = time.monotonic()
        with self.lock:
            if self.dry_pending and not self.primed:
                if now - self.dry_at < 1.5:
                    self.pre = min(self.max_pre, self.pre + self.step)
                    self.underruns += 1
                self.dry_pending = False
            self.fifo.push(up)

    def mark_turn_end(self):
        with self.lock:
            if self.fifo.n > 0:
                self.turn_end = True
                if not self.primed:
                    self.primed = True
                    self.wait_since = None
            else:
                self.turn_end = False
                self.dry_pending = False

    def flush(self):
        with self.lock:
            self.fifo.clear()
            self.primed = False
            self.wait_since = None
            self.turn_end = False
            self.dry_pending = False
            self.last_active = 0.0

    def active(self) -> bool:
        with self.lock:
            return self.primed or self.fifo.n > 0 or (time.monotonic() - self.last_active) < self.tail

    def callback(self, outdata, frames, time_info, status):
        now = time.monotonic()
        out = np.zeros(frames, np.int16)
        with self.lock:
            if not self.primed and self.fifo.n > 0:
                if self.wait_since is None:
                    self.wait_since = now
                if self.fifo.n >= self.pre or now - self.wait_since > 0.35:
                    self.primed = True
                    self.wait_since = None
            if self.primed:
                out, got = self.fifo.pop(frames)
                if got > 0:
                    self.last_active = now
                if got < frames:
                    self.primed = False
                    self.wait_since = None
                    if self.turn_end:
                        self.turn_end = False
                        self.dry_pending = False
                        self.pre = max(self.min_pre, self.pre - self.step // 2)
                    else:
                        self.dry_pending = True
                        self.dry_at = now
        outdata[:, 0] = out
        self.level = _rms(out)
        n = frames // 3 * 3
        ref = out[:n].reshape(-1, 3).astype(np.int32).mean(axis=1).astype(np.int16)
        self.far.push(ref)


# =====================================================================================
# MIC PROCESSOR: WebRTC front-end + gate + echo-aware barge-in
# =====================================================================================
class MicResult:
    __slots__ = ("send", "started", "barge", "closed", "rms", "thr", "far_peak", "prob")

    def __init__(self):
        self.send = []
        self.started = False
        self.barge = False
        self.closed = False
        self.rms = self.thr = self.far_peak = self.prob = 0.0


class MicProcessor:
    def __init__(self, cfg, apm=None):
        self.cfg = cfg
        self.apm = apm
        bm = cfg.BLOCK_MS
        self.noise_floor = 30.0
        self.hangover = 0
        self.trail = 0
        self.speaking = False
        self.barge_count = 0
        self.r_est = cfg.ECHO_RATIO_INIT
        self.preroll = deque(maxlen=max(1, cfg.PREROLL_MS // bm))
        self.far_hist = deque(maxlen=max(1, cfg.FAR_PEAK_MS // bm))
        self.hangover_blocks = max(1, cfg.HANGOVER_MS // bm)
        self.trail_blocks = max(1, (cfg.VAD_SILENCE_MS + 500) // bm)
        self.needs_apm_reset = False
        self.last = MicResult()

    def reset(self):
        self.hangover = 0
        self.trail = 0
        self.speaking = False
        self.barge_count = 0
        self.preroll.clear()

    def threshold(self):
        c = self.cfg
        return min(c.MAX_THR, max(c.MIN_RMS, self.noise_floor * c.NOISE_MULT))

    def process(self, near: np.ndarray, far: np.ndarray, ai_active: bool) -> MicResult:
        c = self.cfg
        res = MicResult()

        if self.apm is not None:
            if self.needs_apm_reset:
                self.apm.reset()
                self.needs_apm_reset = False
            clean = self.apm.process(near, far)
            prob = float(self.apm.speech_probability)
        else:
            clean, prob = near, 1.0

        rms = _rms(clean)
        self.far_hist.append(_rms(far))
        far_peak = max(self.far_hist) if self.far_hist else 0.0
        thr_quiet = self.threshold()
        res.rms, res.prob, res.far_peak, res.thr = rms, prob, far_peak, thr_quiet
        data = clean.tobytes()

        if not c.GATE:
            res.send = [data]
            now_speaking = rms > thr_quiet
            res.started = now_speaking and not self.speaking
            self.speaking = now_speaking
            self.last = res
            return res

        is_speech = False
        if ai_active and not self.speaking:
            echo_thr = max(c.BARGE_MIN_RMS, thr_quiet, far_peak * self.r_est * c.BARGE_MARGIN)
            res.thr = echo_thr
            cand = rms > echo_thr and prob >= c.BARGE_MIN_PROB
            if cand:
                self.barge_count += 1
            else:
                self.barge_count = max(0, self.barge_count - 1)
                if far_peak > 200:
                    ratio = rms / (far_peak + 1.0)
                    a = 0.15 if ratio > self.r_est else 0.03
                    self.r_est = min(1.0, max(0.02, self.r_est + (ratio - self.r_est) * a))
            if self.barge_count >= c.BARGE_FRAMES:
                is_speech = True
                res.barge = True
                self.barge_count = 0
        else:
            self.barge_count = 0
            is_speech = rms > thr_quiet and prob >= c.MIN_SPEECH_PROB
            if not is_speech and self.hangover == 0:
                self.noise_floor = min(c.MAX_NOISE_FLOOR, self.noise_floor * 0.96 + rms * 0.04)

        if is_speech:
            if not self.speaking:
                self.speaking = True
                res.started = True
            self.hangover = self.hangover_blocks
            self.trail = self.trail_blocks
            res.send = [b.tobytes() for b in self.preroll] + [data]
            self.preroll.clear()
        elif self.hangover > 0:
            self.hangover -= 1
            res.send = [data]
            if self.hangover == 0:
                self.speaking = False
                res.closed = True
        elif self.trail > 0:
            self.trail -= 1
            res.send = [bytes(len(data))]
        else:
            self.preroll.append(clean.copy())

        self.last = res
        return res


# =====================================================================================
# MAIN APP
# =====================================================================================
class ResetSession(Exception):
    pass


class LiveVoiceChat:
    def __init__(self, cfg=Cfg):
        self.cfg = cfg
        api_key = api_key_con
        if not api_key:
            print("[ERROR] GEMINI_API_KEY is not set.\n"
                  "  PowerShell:  $env:GEMINI_API_KEY='your_key'\n"
                  "  or put GEMINI_API_KEY=your_key in a .env file next to this script.")
            sys.exit(1)
        self.client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})

        self.history = load_history()
        self.sens = float(cfg.SENSITIVITY)
        self.ui_clients = set()
        self.ui_server = None
        self._ui_task = None
        self._ui_state = "offline"
        self.thinking_until = 0.0
        self.conn_status = "connecting"
        self.last_turn = {"user": "", "ai": ""}
        self.device_info = {}
        self.apm_delay = None
        self._apm_dirty = False
        self.muted = False
        self.debug = bool(cfg.DEBUG)

        # audio
        self.block = cfg.SEND_RATE * cfg.BLOCK_MS // 1000
        self.far_fifo = SampleFIFO()
        self.playback = Playback(cfg, self.far_fifo)
        self.apm = self._make_apm()
        self.mic = MicProcessor(cfg, self.apm)
        self.in_stream = None
        self.out_stream = None
        self.far_max = cfg.SEND_RATE // 5

        # async state
        self.loop = None
        self.mic_q = None
        self.session_active = False
        self.reset_event = None
        self.drop_until = 0.0
        self._ws_send_lock = None

        # Visual State Controller (global CURRENT_SCREEN_STATE + 30s auto-wipeout timer)
        self.visual_controller = VisualStateController(broadcast_fn=self.emit, auto_close_seconds=30.0)
        self.visual_controller.set_state_changed_hook(self._on_visual_state_changed)
        self._active_session = None
        self._tool_called_this_turn = False
        self._last_pushed_screen_notice = ""

        # Synchronized multi-task queue
        self.task_queue = TaskQueueManager(emit_fn=self.emit)

        # per-turn state
        self.user_buf, self.ai_buf = [], []
        self.pending = []
        self.pending_bytes = 0
        self.reply_state = "IDLE"            # IDLE | BUFFERING | OPEN | SUPPRESSED
        self.gate_timer = None
        self.last_user_tx = 0.0
        self.last_speech_time = time.monotonic()
        self.current_speaker = None
        self._cb_err_printed = False

    # ---------------- audio setup ----------------
    def _make_apm(self):
        c = self.cfg
        if not (HAVE_APM and (c.AEC or c.NS_LEVEL >= 0 or c.AGC or c.HPF)):
            if not HAVE_APM:
                print("[WARN] pywebrtc-audio not installed -> NO echo cancellation / noise suppression. "
                      "Run: pip install pywebrtc-audio")
            return None
        return AudioProcessor(
            sample_rate=c.SEND_RATE,
            echo_cancellation=bool(c.AEC),
            noise_suppression=c.NS_LEVEL >= 0,
            ns_level=max(0, c.NS_LEVEL),
            auto_gain_control=bool(c.AGC),
            high_pass_filter=bool(c.HPF),
            stream_delay_ms=int(self.apm_delay or c.DELAY_MS or 60),
        )

    def _open_streams(self):
        c = self.cfg
        self.out_stream = sd.OutputStream(
            samplerate=c.OUT_RATE, channels=1, dtype="int16",
            blocksize=c.OUT_RATE * c.BLOCK_MS // 1000, latency=c.OUT_LATENCY,
            device=c.OUT_DEVICE, callback=self.playback.callback)
        self.in_stream = sd.InputStream(
            samplerate=c.SEND_RATE, channels=1, dtype="int16",
            blocksize=self.block, latency="low",
            device=c.IN_DEVICE, callback=self._mic_cb)
        self.out_stream.start()
        self.in_stream.start()
        if self.apm is not None:
            if c.DELAY_MS is not None:
                delay = int(c.DELAY_MS)
            else:
                delay = int((self.in_stream.latency + self.out_stream.latency) * 1000) + int(c.EXTRA_DELAY_MS)
            self.apm.stream_delay_ms = delay
            self.apm_delay = delay
            print(f"[AUDIO] AEC={'on' if c.AEC else 'off'}  NS={c.NS_LEVEL}  AGC={'on' if c.AGC else 'off'}  "
                  f"delay-hint={delay} ms  sensitivity={self.sens:.1f}x")
        try:
            mic_name = sd.query_devices(self.in_stream.device)['name']
            spk_name = sd.query_devices(self.out_stream.device)['name']
            self.device_info = {"mic": str(mic_name), "speaker": str(spk_name)}
            print(f"[AUDIO] mic: {mic_name} | speaker: {spk_name}")
        except Exception:
            pass

    def _close_streams(self):
        for s in (self.in_stream, self.out_stream):
            if s is not None:
                try:
                    s.stop()
                    s.close()
                except Exception:
                    pass

    # ---------------- mic callback (audio thread) ----------------
    def _post(self, item):
        try:
            self.loop.call_soon_threadsafe(self.mic_q.put_nowait, item)
        except RuntimeError:
            pass

    def _mic_cb(self, indata, frames, time_info, status):
        try:
            if self._apm_dirty:
                self._apm_dirty = False
                self.apm = self._make_apm()
                self.mic.apm = self.apm
            near = indata[:, 0].copy()
            far, _ = self.far_fifo.pop(len(near))
            self.far_fifo.trim(self.far_max)
            if self.muted:
                self.mic.reset()
                return
            if self.sens != 1.0:
                near = np.clip(near.astype(np.float32) * self.sens, -32768, 32767).astype(np.int16)

            # Keep barge-in protection active both while speaking AND during the brief
            # inter-task gap so 20ms expo noise blips never wipe an active showcase tour.
            ai_or_queue_busy = self.playback.active() or self.task_queue.has_active_or_pending()
            res = self.mic.process(near, far, ai_or_queue_busy)

            if res.barge:
                self.drop_until = time.monotonic() + 4.0
                self.playback.flush()
                self._post(("barge",))
            if self.session_active:
                for b in res.send:
                    self._post(("audio", b))
        except Exception:
            if not self._cb_err_printed:
                self._cb_err_printed = True
                traceback.print_exc()

    # ---------------- live screen state sync to Gemini ----------------
    def _on_visual_state_changed(self, _state_snapshot: dict):
        """Schedules a silent context update to Gemini whenever CURRENT_SCREEN_STATE changes."""
        if not self.loop or not self.session_active or not self._active_session:
            return
        notice = format_screen_state_prompt()
        if notice == self._last_pushed_screen_notice:
            return
        self._last_pushed_screen_notice = notice
        try:
            self.loop.create_task(self._push_screen_context_to_gemini(notice))
        except RuntimeError:
            pass

    async def _push_screen_context_to_gemini(self, notice: str):
        session = self._active_session
        if not session or not self.session_active:
            return
        try:
            async with self._ws_send_lock:
                await session.send_client_content(
                    turns=[types.Content(role="user", parts=[types.Part.from_text(text=notice)])],
                    turn_complete=False,
                )
        except Exception:
            pass

    def _sync_screen_with_ai_speech(self):
        """Safety net: if visitor asked to view/change a product and the AI speaks about
        a specific product without having called a screen tool, align the screen."""
        if self._tool_called_this_turn:
            return
        user_so_far = "".join(self.user_buf).lower()
        if not any(cue in user_so_far for cue in _VISUAL_REQUEST_CUES):
            return
        ai_so_far = "".join(self.ai_buf).lower()
        for prod_id, phrases in _AI_PRODUCT_CUES:
            if any(p in ai_so_far for p in phrases):
                if CURRENT_SCREEN_STATE.get("product_id") != prod_id:
                    prod = catalogue.get_product(prod_id)
                    if prod:
                        self._tool_called_this_turn = True
                        self.visual_controller.handle_proposal(
                            VisualProposal(
                                action=VisualActionType.SHOW_PRODUCT,
                                product_id=prod.product_id,
                                confidence=1.0,
                                reason="Auto-aligned screen with AI spoken response",
                            ),
                            notify_agent=True,
                        )
                        print(
                            f"\n[SCREEN AUTO-SYNC] -> SHOW_PRODUCT: {prod.product_name} ({prod.product_id})",
                            flush=True,
                        )
                break

    # ---------------- Gemini tool declarations & execution ----------------
    def _build_tools(self):
        product_ids = [p.product_id for p in catalogue.list_products()]
        show_product_decl = types.FunctionDeclaration(
            name="show_product",
            description=(
                "Display a Mustafa Enterprises product image and verified specifications on the stall digital screen. "
                "Automatically selects an unseen image for that product unless image_id is specified."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "product_id": types.Schema(
                        type=types.Type.STRING,
                        enum=product_ids,
                        description="Exact approved catalogue product_id to show on screen.",
                    ),
                    "image_id": types.Schema(
                        type=types.Type.STRING,
                        description="Optional specific image_id if a particular variant photo is requested.",
                    ),
                },
                required=["product_id"],
            ),
        )
        show_next_image_decl = types.FunctionDeclaration(
            name="show_next_image",
            description=(
                "Show the NEXT unseen image in the current product, or across other products in the SAME CATEGORY "
                "(e.g. Belts, Drawcords & Trims, Suspenders, Ribbons & Trims, Yarn & Thread)."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "scope": types.Schema(
                        type=types.Type.STRING,
                        enum=["category", "product"],
                        description="Use 'category' (default) to browse all unseen images in the same category, or 'product' to stay within the single product.",
                    ),
                    "product_id": types.Schema(
                        type=types.Type.STRING,
                        enum=product_ids,
                        description="Optional product_id to start from if no product is currently open.",
                    ),
                },
                required=[],
            ),
        )
        expand_image_decl = types.FunctionDeclaration(
            name="expand_image",
            description="Zoom in or expand the product image currently shown on the stall digital screen.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        )
        close_showcase_decl = types.FunctionDeclaration(
            name="close_showcase",
            description="Close or hide the product display showcase on the stall digital screen.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        )
        enqueue_tasks_decl = types.FunctionDeclaration(
            name="enqueue_tasks",
            description=(
                "Queue an ordered sequence of tasks whenever the visitor asks 2+ distinct questions/topics, "
                "asks to see 'your samples' / 'what kinds of products you make' / 'all samples one by one', "
                "or asks for a few samples of a category (e.g. drawcords or belts/buckles). "
                "ALWAYS call this even if samples were shown earlier in the conversation. "
                "Each task runs strictly one by one after the previous spoken audio finishes."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "tasks": types.Schema(
                        type=types.Type.ARRAY,
                        description="Ordered list of tasks to execute sequentially one by one.",
                        items=types.Schema(
                            type=types.Type.OBJECT,
                            properties={
                                "task_type": types.Schema(
                                    type=types.Type.STRING,
                                    enum=["explain", "show_image", "show_next_image"],
                                    description=(
                                        "'explain' for answering a question/topic; "
                                        "'show_image' for displaying a specific product_id on screen and explaining it; "
                                        "'show_next_image' for advancing to the next unseen photo in the current product/category."
                                    ),
                                ),
                                "instruction": types.Schema(
                                    type=types.Type.STRING,
                                    description="Clear description of what this single task should answer or show (in the active conversation language).",
                                ),
                                "product_id": types.Schema(
                                    type=types.Type.STRING,
                                    enum=product_ids,
                                    description="Product ID when task_type is 'show_image' (or starting product for 'show_next_image').",
                                ),
                                "scope": types.Schema(
                                    type=types.Type.STRING,
                                    enum=["category", "product"],
                                    description="Scope when advancing through multiple images ('category' or 'product').",
                                ),
                            },
                            required=["task_type", "instruction"],
                        ),
                    )
                },
                required=["tasks"],
            ),
        )
        return [
            types.Tool(
                function_declarations=[
                    show_product_decl,
                    show_next_image_decl,
                    expand_image_decl,
                    close_showcase_decl,
                    enqueue_tasks_decl,
                ]
            )
        ]

    def _build_screen_result_payload(self, prod_id: str, status: str) -> dict:
        prod = catalogue.get_product(prod_id)
        unseen_prod, unseen_cat = catalogue.count_unseen_in_scope(
            prod_id, self.visual_controller.shown_images
        )
        return {
            "status": status,
            "screen_state": format_screen_state_prompt(),
            "product_id": prod.product_id if prod else prod_id,
            "category": prod.category if prod else None,
            "product_name": prod.product_name if prod else None,
            "product_name_urdu": prod.product_name_urdu if prod else None,
            "displayed_image_id": CURRENT_SCREEN_STATE.get("image_id"),
            "displayed_photo_title": CURRENT_SCREEN_STATE.get("image_title"),
            "displayed_photo_description": CURRENT_SCREEN_STATE.get("image_description"),
            "verified_description_urdu": prod.verified_description_urdu if prod else None,
            "remaining_unseen_in_product": unseen_prod,
            "remaining_unseen_in_category": unseen_cat,
            "shown_images_so_far": list(self.visual_controller.shown_images),
        }

    def _apply_visual_task(
        self, task: TaskItem, reason_prefix: str, is_retry: bool = False
    ) -> Optional[str]:
        """Executes screen update for a `show_image` or `show_next_image` TaskItem.
        If `is_retry=True` and the target product is already loaded on screen, keeps the
        current image instead of skipping ahead.
        """
        target_pid = task.product_id or CURRENT_SCREEN_STATE.get("product_id")
        if not target_pid:
            return None

        self._tool_called_this_turn = True

        if (
            is_retry
            and CURRENT_SCREEN_STATE.get("product_id") == target_pid
            and CURRENT_SCREEN_STATE.get("mode") != VisualMode.HIDDEN.value
        ):
            return target_pid

        use_next = (
            task.task_type == "show_next_image"
            or (
                CURRENT_SCREEN_STATE.get("product_id") == target_pid
                and CURRENT_SCREEN_STATE.get("mode") != VisualMode.HIDDEN.value
            )
        )
        if use_next:
            self.visual_controller.handle_proposal(
                VisualProposal(
                    action=VisualActionType.SHOW_NEXT_IMAGE,
                    product_id=target_pid,
                    scope=task.scope,
                    confidence=1.0,
                    reason=f"{reason_prefix} show_next_image(scope={task.scope})",
                ),
                notify_agent=False,
            )
        else:
            self.visual_controller.handle_proposal(
                VisualProposal(
                    action=VisualActionType.SHOW_PRODUCT,
                    product_id=target_pid,
                    image_id=task.image_id,
                    confidence=1.0,
                    reason=f"{reason_prefix} show_product({target_pid})",
                ),
                notify_agent=False,
            )
        return CURRENT_SCREEN_STATE.get("product_id") or target_pid

    def _start_enqueued_batch(self, raw_tasks: List[Dict[str, Any]], source_label: str = "tool") -> Optional[TaskItem]:
        # If starting a multi-product showcase tour (4+ show_image steps), reset seen history
        # so a new visitor joining mid-session gets a complete fresh tour from Product 1.
        show_steps = sum(
            1 for t in raw_tasks if str(t.get("task_type") or "").lower() == "show_image"
        )
        if show_steps >= 4:
            self.visual_controller.reset_shown_history()

        first_task = self.task_queue.enqueue_batch(raw_tasks)
        if not first_task:
            return None
        print(
            f"\n[TASK QUEUE] Enqueued {first_task.total} task(s) ({source_label}). "
            f"Starting Task 1/{first_task.total}: [{first_task.task_type}] {first_task.instruction}",
            flush=True,
        )
        return first_task

    def _execute_visual_tool(self, name: str, args: dict) -> dict:
        if self._drop_active():
            return {"status": "cancelled_by_barge_in"}

        if name == "show_product":
            prod_id = str(args.get("product_id", "")).strip()
            image_id = str(args.get("image_id") or "").strip() or None
            prod = catalogue.get_product(prod_id)
            if not prod:
                return {
                    "status": "invalid_product_id",
                    "valid_ids": [p.product_id for p in catalogue.list_products()],
                }
            self._tool_called_this_turn = True
            self.visual_controller.handle_proposal(
                VisualProposal(
                    action=VisualActionType.SHOW_PRODUCT,
                    product_id=prod.product_id,
                    image_id=image_id,
                    confidence=1.0,
                    reason=f"Tool call show_product({prod.product_id}, image_id={image_id})",
                ),
                notify_agent=False,
            )
            img_shown = CURRENT_SCREEN_STATE.get("image_id")
            print(
                f"\n[SCREEN TOOL] -> SHOW_PRODUCT: {prod.product_name} ({prod.product_id}) | image={img_shown}",
                flush=True,
            )
            return self._build_screen_result_payload(prod.product_id, "displayed_on_screen")

        if name == "show_next_image":
            scope = str(args.get("scope") or "category").strip().lower()
            if scope not in ("category", "product"):
                scope = "category"
            base_prod_id = (
                str(args.get("product_id") or "").strip()
                or CURRENT_SCREEN_STATE.get("product_id")
            )
            if not base_prod_id:
                return {"status": "no_active_product_or_category"}

            self._tool_called_this_turn = True
            event = self.visual_controller.handle_proposal(
                VisualProposal(
                    action=VisualActionType.SHOW_NEXT_IMAGE,
                    product_id=base_prod_id,
                    scope=scope,
                    confidence=1.0,
                    reason=f"Tool call show_next_image(scope={scope})",
                ),
                notify_agent=False,
            )
            if not event:
                return {"status": "no_more_images_available"}
            active_prod_id = CURRENT_SCREEN_STATE.get("product_id") or base_prod_id
            img_shown = CURRENT_SCREEN_STATE.get("image_id")
            print(
                f"\n[SCREEN TOOL] -> SHOW_NEXT_IMAGE ({scope}): {active_prod_id} | image={img_shown}",
                flush=True,
            )
            return self._build_screen_result_payload(active_prod_id, "displayed_next_image")

        if name == "expand_image":
            self._tool_called_this_turn = True
            event = self.visual_controller.handle_proposal(
                VisualProposal(action=VisualActionType.EXPAND_IMAGE, confidence=1.0),
                notify_agent=False,
            )
            print("\n[SCREEN TOOL] -> EXPAND_IMAGE", flush=True)
            return {"status": "expanded" if event else "no_image_open_to_expand"}

        if name == "close_showcase":
            self._tool_called_this_turn = True
            self.visual_controller.handle_proposal(
                VisualProposal(action=VisualActionType.CLOSE_SHOWCASE, confidence=1.0),
                notify_agent=False,
            )
            print("\n[SCREEN TOOL] -> CLOSE_SHOWCASE", flush=True)
            return {"status": "closed", "screen_state": format_screen_state_prompt()}

        if name == "enqueue_tasks":
            raw_tasks = args.get("tasks") or []
            first_task = self._start_enqueued_batch(raw_tasks, source_label="tool")
            if not first_task:
                return {"status": "no_valid_tasks"}
            resp: Dict[str, Any] = {
                "status": "task_1_active",
                "total_tasks": first_task.total,
                "remaining_queued": self.task_queue.pending_count,
                "active_task": {
                    "index": first_task.index,
                    "total": first_task.total,
                    "task_type": first_task.task_type,
                    "instruction": first_task.instruction,
                },
                "directive": (
                    f"Speak aloud RIGHT NOW about Task 1 of {first_task.total} ({first_task.instruction}). "
                    f"Keep it concise (15-30 words). Do NOT stay silent after this tool call. "
                    f"Tasks 2..{first_task.total} will fire automatically one by one after you finish speaking."
                ),
            }
            if first_task.task_type in ("show_image", "show_next_image"):
                active_pid = self._apply_visual_task(first_task, "Task 1", is_retry=False)
                if active_pid:
                    resp["screen"] = self._build_screen_result_payload(
                        active_pid, "displayed_for_task_1"
                    )
            return resp

        return {"status": "unknown_tool", "name": name}

    async def _on_tool_call(self, session, tool_call):
        if self.reply_state in ("IDLE", "BUFFERING"):
            self._cancel_gate_timer()
            self.reply_state = "OPEN"

        function_responses = []
        for fc in tool_call.function_calls:
            result = self._execute_visual_tool(fc.name, dict(fc.args or {}))
            function_responses.append(
                types.FunctionResponse(
                    id=fc.id,
                    name=fc.name,
                    response=result,
                )
            )
        if function_responses:
            async with self._ws_send_lock:
                await session.send_tool_response(function_responses=function_responses)

    # ---------------- synchronized sequential task dispatcher ----------------
    async def _wait_and_dispatch_next_task(self, expected_gen: int, retry_current: bool = False):
        """Waits until current spoken audio has completely finished playing out,
        then dispatches the active task (if Gemini ended tool turn silently) or the
        next queued task cleanly without overlapping.
        Note: Muting the mic does NOT cancel the queue; only real barge-in or new user
        utterances clear it.
        """
        try:
            # 1. Wait until speaker playback drains completely (including tail guard)
            while self.session_active and self.task_queue.generation_id == expected_gen:
                if self._drop_active():
                    self.task_queue.clear(reason="interrupted_while_waiting_for_next_task")
                    return
                if not self.playback.active() and not self.task_queue.turn_in_progress:
                    break
                await asyncio.sleep(0.05)

            # 2. Brief natural pause between tasks (skip extra delay if retrying silent Task 1)
            if not retry_current:
                await asyncio.sleep(self.cfg.TASK_GAP_SECONDS)

            if (
                not self.session_active
                or not self._active_session
                or self.task_queue.generation_id != expected_gen
            ):
                return
            if self._drop_active():
                self.task_queue.clear(reason="interrupted_before_task_dispatch")
                return

            if retry_current and self.task_queue.active_task is not None:
                target_task = self.task_queue.active_task
                self.task_queue.turn_in_progress = True
                self.task_queue.active_task_spoken = False
            else:
                target_task = self.task_queue.pop_next()

            if not target_task:
                return

            print(
                f"\n[TASK QUEUE] Firing Task {target_task.index}/{target_task.total}: "
                f"[{target_task.task_type}] {target_task.instruction}",
                flush=True,
            )

            # Reset per-turn buffers and open reply gate immediately (0 ms delay)
            self._cancel_gate_timer()
            self.user_buf.clear()
            self.ai_buf.clear()
            self.pending, self.pending_bytes = [], 0
            self.reply_state = "OPEN"
            self.current_speaker = None
            self._tool_called_this_turn = False

            screen_instruction = ""
            if target_task.task_type in ("show_image", "show_next_image"):
                active_pid = self._apply_visual_task(
                    target_task,
                    f"Queued Task {target_task.index}/{target_task.total}",
                    is_retry=retry_current,
                )
                if active_pid:
                    self._last_pushed_screen_notice = format_screen_state_prompt()
                    screen_instruction = (
                        f"\n{self._last_pushed_screen_notice}\n"
                        f"The screen has already been updated to this sample. Describe ONLY the currently "
                        f"displayed image above accurately."
                    )

            remaining_after = self.task_queue.pending_count
            tail_note = (
                f"Do NOT cover the remaining {remaining_after} task(s) yet; they will run automatically after you finish."
                if remaining_after > 0
                else "This is the final task in the visitor's request."
            )
            prompt_msg = (
                f"[QUEUED TASK {target_task.index} OF {target_task.total} — EXECUTE NOW]\n"
                f"Task goal: {target_task.instruction}"
                f"{screen_instruction}\n"
                f"Speak aloud now in the active conversation language (15-30 words). {tail_note}"
            )

            self.thinking_until = time.monotonic() + 15.0
            async with self._ws_send_lock:
                await self._active_session.send_client_content(
                    turns=[types.Content(role="user", parts=[types.Part.from_text(text=prompt_msg)])],
                    turn_complete=True,
                )
        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"[WARN] Task queue dispatch error: {e}", flush=True)
            self.task_queue.clear(reason="dispatch_error")

    # ---------------- Gemini output handling (event loop thread) ----------------
    def _drop_active(self):
        return time.monotonic() < self.drop_until

    def _on_user_text(self, chunk):
        now = time.monotonic()
        self.last_user_tx = now
        self.last_speech_time = now
        if self.current_speaker != "user":
            print("\nYou: ", end="", flush=True)
            self.current_speaker = "user"
        print(chunk, end="", flush=True)
        self.user_buf.append(chunk)
        self.emit({"type": "user_text", "text": chunk})

        text = clean_user_text("".join(self.user_buf))
        if text and not is_backchannel(text):
            if self.task_queue.has_active_or_pending() and (now - self.task_queue.enqueued_at) > 0.8:
                self.task_queue.clear(reason="user_new_utterance")
            if self.reply_state == "BUFFERING":
                self._release_gate()

    def _on_model_output(self, kind, payload):
        if self._drop_active():
            return
        if self.task_queue.active_task is not None:
            self.task_queue.active_task_spoken = True
        if self.reply_state == "IDLE":
            text = clean_user_text("".join(self.user_buf))
            if text and not is_backchannel(text):
                self.reply_state = "OPEN"            # fast path: 0 ms added latency
            else:
                self.reply_state = "BUFFERING"
                self._cancel_gate_timer()
                self.gate_timer = self.loop.call_later(self.cfg.GATE_HOLD_MS / 1000.0, self._eval_gate)
        if self.reply_state == "SUPPRESSED":
            return
        if self.reply_state == "BUFFERING":
            self.pending.append((kind, payload))
            self.pending_bytes += len(payload) if kind == "audio" else 0
            if self.pending_bytes > self.cfg.MAX_BUFFER_BYTES or len(self.pending) > 60:
                self._release_gate()
            return
        self._deliver(kind, payload)

    def _deliver(self, kind, payload):
        if kind == "audio":
            self.playback.push24(payload)
        else:
            if self.current_speaker != "ai":
                print("\nAI: ", end="", flush=True)
                self.current_speaker = "ai"
            print(payload, end="", flush=True)
            self.ai_buf.append(payload)
            self._sync_screen_with_ai_speech()
            self.emit({"type": "ai_text", "text": payload})

    def _cancel_gate_timer(self):
        if self.gate_timer is not None:
            self.gate_timer.cancel()
            self.gate_timer = None

    def _release_gate(self):
        self._cancel_gate_timer()
        self.reply_state = "OPEN"
        items, self.pending, self.pending_bytes = self.pending, [], 0
        for kind, payload in items:
            self._deliver(kind, payload)

    def _suppress_gate(self, text):
        self._cancel_gate_timer()
        self.reply_state = "SUPPRESSED"
        self.pending, self.pending_bytes = [], 0
        self.playback.flush()
        self.thinking_until = 0.0
        print(f"\n[ignored backchannel: \"{text}\"]", flush=True)
        self.emit({"type": "event", "name": "ignored_backchannel", "text": text})

    def _eval_gate(self):
        self.gate_timer = None
        if self.reply_state != "BUFFERING":
            return
        text = clean_user_text("".join(self.user_buf))
        age_ms = (time.monotonic() - self.last_user_tx) * 1000.0
        if text and is_backchannel(text) and age_ms >= self.cfg.MIN_STABILITY_MS:
            self._suppress_gate(text)
        else:
            self._release_gate()                     # fail-open

    def _reset_turn(self):
        self._cancel_gate_timer()
        self.user_buf.clear()
        self.ai_buf.clear()
        self.pending, self.pending_bytes = [], 0
        self.reply_state = "IDLE"
        self.current_speaker = None
        self._tool_called_this_turn = False

    def _on_interrupted(self):
        self.playback.flush()
        self.task_queue.clear(reason="server_interrupted")
        self._cancel_gate_timer()
        self.pending, self.pending_bytes = [], 0
        self.reply_state = "IDLE"
        self.drop_until = 0.0
        self.current_speaker = None
        self.thinking_until = 0.0
        print("\n[Interrupted]", flush=True)
        self.emit({"type": "event", "name": "interrupted"})

    def _on_turn_complete(self):
        if self.reply_state == "BUFFERING":
            self._eval_gate()
        self.playback.mark_turn_end()
        self.task_queue.turn_in_progress = False

        user_text = clean_user_text("".join(self.user_buf))
        ai_text = "".join(self.ai_buf).strip()
        tool_called = self._tool_called_this_turn

        if self.reply_state != "SUPPRESSED":
            if user_text:
                self.history.append({"role": "user", "text": user_text})
            if ai_text:
                self.history.append({"role": "model", "text": ai_text})
            if user_text or ai_text:
                self.history = self.history[-self.cfg.MAX_HISTORY_TURNS:]
                self.last_turn = {"user": user_text, "ai": ai_text}
                self.emit({"type": "turn_complete", "userText": user_text, "aiText": ai_text})
                try:
                    save_history(self.history)
                except Exception as e:
                    print(f"[WARN] could not save history: {e}")

        was_spoken = self.task_queue.active_task_spoken
        has_active = self.task_queue.active_task is not None
        has_pending = self.task_queue.has_pending()
        gen = self.task_queue.generation_id

        self.drop_until = 0.0
        self.thinking_until = 0.0
        self._reset_turn()
        print()

        # Case 1: Gemini ended its tool-call turn silently without speaking Task 1 -> execute Task 1 now
        if has_active and not was_spoken:
            self.task_queue.schedule_next_after_audio(
                self._wait_and_dispatch_next_task(gen, retry_current=True)
            )
        # Case 2: Current task finished speaking and more tasks remain -> dispatch next after audio drains
        elif has_pending:
            self.task_queue.schedule_next_after_audio(
                self._wait_and_dispatch_next_task(gen, retry_current=False)
            )
        # Case 3: Safety net — visitor explicitly asked for ALL samples/products one by one,
        # but Gemini answered only 1 item without calling enqueue_tasks -> start the 8-product tour!
        elif (
            user_text
            and not tool_called
            and _is_full_showcase_request(user_text)
        ):
            self.task_queue.active_task = None
            auto_tasks = [
                {"task_type": "show_image", "product_id": pid, "instruction": instr}
                for pid, instr in CORE_SHOWCASE_TOUR
            ]
            first = self._start_enqueued_batch(auto_tasks, source_label="auto_full_tour")
            if first:
                self.task_queue.turn_in_progress = False
                self.task_queue.schedule_next_after_audio(
                    self._wait_and_dispatch_next_task(
                        self.task_queue.generation_id, retry_current=True
                    )
                )
        else:
            self.task_queue.active_task = None

    async def receive_from_gemini(self, session):
        while True:
            async for response in session.receive():
                if response.tool_call:
                    await self._on_tool_call(session, response.tool_call)
                sc = response.server_content
                if not sc:
                    continue
                if sc.interrupted:
                    self._on_interrupted()
                    continue
                if sc.input_transcription and sc.input_transcription.text:
                    self._on_user_text(sc.input_transcription.text)
                if sc.output_transcription and sc.output_transcription.text:
                    self._on_model_output("text", sc.output_transcription.text)
                if sc.model_turn:
                    for part in sc.model_turn.parts:
                        if part.inline_data and isinstance(part.inline_data.data, bytes):
                            self._on_model_output("audio", part.inline_data.data)
                if sc.turn_complete:
                    self._on_turn_complete()

    # ---------------- mic -> Gemini ----------------
    def _handle_event(self, item):
        if item[0] == "barge":
            self.task_queue.clear(reason="barge_in")
            self._cancel_gate_timer()
            self.pending, self.pending_bytes = [], 0
            self.reply_state = "IDLE"
            print("\n[BARGE-IN] visitor voice detected - AI stopped & queue cleared", flush=True)
            self.emit({"type": "event", "name": "barge_in"})

    async def send_mic(self, session):
        rate = self.cfg.SEND_RATE
        while True:
            item = await self.mic_q.get()
            if item[0] != "audio":
                self._handle_event(item)
                continue
            chunks = [item[1]]
            while True:
                try:
                    nxt = self.mic_q.get_nowait()
                except asyncio.QueueEmpty:
                    break
                if nxt[0] == "audio":
                    chunks.append(nxt[1])
                else:
                    self._handle_event(nxt)
            async with self._ws_send_lock:
                await session.send_realtime_input(
                    audio=types.Blob(data=b"".join(chunks), mime_type=f"audio/pcm;rate={rate}"))

    # ---------------- controls ----------------
    def manual_interrupt(self):
        self.drop_until = time.monotonic() + 15.0
        self.playback.flush()
        self.task_queue.clear(reason="manual_interrupt")
        self._cancel_gate_timer()
        self.pending, self.pending_bytes = [], 0
        self.reply_state = "IDLE"
        print("\n[MANUAL INTERRUPT] AI stopped & queue cleared", flush=True)
        self.emit({"type": "event", "name": "manual_interrupt"})

    def toggle_mute(self):
        self.muted = not self.muted
        self.mic.reset()
        print(f"\n[MIC {'MUTED' if self.muted else 'LIVE'}]", flush=True)
        self.emit({"type": "state", "state": self._ui_state, "muted": self.muted})

    def change_sens(self, delta):
        self.apply_setting("sensitivity", self.sens + delta)
        print(f"\n[SENSITIVITY] {self.sens:.1f}x", flush=True)

    def toggle_debug(self):
        self.debug = not self.debug
        print(f"\n[DEBUG {'ON' if self.debug else 'OFF'}]", flush=True)

    def new_visitor(self):
        print("\n[NEW VISITOR] clearing conversation & task queue...", flush=True)
        self.history = []
        try:
            if os.path.exists(self.cfg.HISTORY_FILE):
                os.remove(self.cfg.HISTORY_FILE)
        except Exception:
            pass
        self.playback.flush()
        self.task_queue.clear(reason="new_visitor")
        self.mic.reset()
        self.mic.needs_apm_reset = True
        self._reset_turn()
        self.drop_until = 0.0
        self.thinking_until = 0.0
        self.last_turn = {"user": "", "ai": ""}
        self._last_pushed_screen_notice = ""
        self.visual_controller.reset_session()
        self.emit({"type": "reset"})
        self.reset_event.set()

    def _start_hotkeys(self):
        if not self.cfg.HOTKEYS:
            return
        if pynput_keyboard is None:
            print("[WARN] pynput not available - hotkeys disabled (SPACE interrupt will not work). "
                  "pip install pynput")
            return
        loop = self.loop

        def on_press(key):
            try:
                if key == pynput_keyboard.Key.space:
                    loop.call_soon_threadsafe(self.manual_interrupt)
                    return
                ch = getattr(key, "char", None)
                if not ch:
                    return
                ch = ch.lower()
                if ch == "r":
                    loop.call_soon_threadsafe(self.new_visitor)
                elif ch == "m":
                    loop.call_soon_threadsafe(self.toggle_mute)
                elif ch in ("+", "="):
                    loop.call_soon_threadsafe(self.change_sens, 0.1)
                elif ch in ("-", "_"):
                    loop.call_soon_threadsafe(self.change_sens, -0.1)
                elif ch == "d":
                    loop.call_soon_threadsafe(self.toggle_debug)
            except Exception:
                pass

        self._listener = pynput_keyboard.Listener(on_press=on_press)
        self._listener.daemon = True
        self._listener.start()
        print("[KEYS] SPACE=stop AI  R=new visitor  M=mute  +/-=sensitivity  D=debug")

    async def debug_task(self):
        while True:
            await asyncio.sleep(0.5)
            if not self.debug:
                continue
            r = self.mic.last
            print(f"\n[dbg] rms={r.rms:6.0f} thr={r.thr:6.0f} floor={self.mic.noise_floor:5.0f} "
                  f"far={r.far_peak:6.0f} r_est={self.mic.r_est:4.2f} prob={r.prob:3.2f} "
                  f"ai={'Y' if self.playback.active() else 'n'} spk={'Y' if self.mic.speaking else 'n'} "
                  f"q={self.task_queue.pending_count} "
                  f"screen={CURRENT_SCREEN_STATE.get('product_id')}:{CURRENT_SCREEN_STATE.get('image_id')} "
                  f"underruns={self.playback.underruns} pre={self.playback.pre * 1000 // self.cfg.OUT_RATE}ms",
                  flush=True)

    async def reset_watcher(self):
        await self.reset_event.wait()
        self.reset_event.clear()
        raise ResetSession()

    # ---------------- frontend link (WebSocket) ----------------
    def emit(self, msg):
        if not self.ui_clients or ws_broadcast is None:
            return
        try:
            ws_broadcast(self.ui_clients, json.dumps(msg, ensure_ascii=False))
        except Exception:
            pass

    def get_settings(self):
        out = {}
        for sp in SETTINGS:
            out[sp["key"]] = self.sens if sp["key"] == "sensitivity" else getattr(self.cfg, sp["attr"])
        return out

    def save_ui_settings(self):
        try:
            with open(self.cfg.SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.get_settings(), f, indent=2)
        except Exception as e:
            print(f"[WARN] could not save settings: {e}")

    def apply_setting(self, key, value, save=True, broadcast=True):
        spec = SETTINGS_BY_KEY.get(key)
        if spec is None:
            return
        ok, v = coerce_setting(spec, value)
        if not ok:
            return
        if key == "sensitivity":
            self.sens = float(v)
        setattr(self.cfg, spec["attr"], v)
        if key in ("aec", "ns_level", "agc"):
            self._apm_dirty = True
        if key == "gate":
            self.mic.reset()
        if save:
            self.save_ui_settings()
        if broadcast:
            self.emit({"type": "settings", "settings": self.get_settings()})

    def reset_settings(self):
        for key, val in DEFAULTS.items():
            self.apply_setting(key, val, save=False, broadcast=False)
        self.save_ui_settings()
        self.emit({"type": "settings", "settings": self.get_settings()})

    def _set_conn(self, status):
        self.conn_status = status
        self.emit({"type": "conn", "status": status})

    def _hello(self):
        return {
            "type": "hello",
            "settings": self.get_settings(),
            "schema": SETTINGS,
            "state": self._ui_state,
            "muted": self.muted,
            "conn": self.conn_status,
            "last_turn": self.last_turn,
            "visual_mode": self.visual_controller.state.mode.value,
            "info": {"model": self.cfg.MODEL_ID, "apm": HAVE_APM, "delay_ms": self.apm_delay,
                     **self.device_info},
        }

    async def _on_ui_message(self, msg):
        t = msg.get("type")
        if t == "set":
            self.apply_setting(msg.get("key"), msg.get("value"))
        elif t == "cmd":
            name = msg.get("name")
            if name == "interrupt":
                self.manual_interrupt()
            elif name == "new_visitor":
                self.new_visitor()
            elif name == "toggle_mute":
                self.toggle_mute()
            elif name == "set_mute":
                if bool(msg.get("value")) != self.muted:
                    self.toggle_mute()
            elif name == "reset_settings":
                self.reset_settings()
        elif t == "visual_ack":
            await self.visual_controller.handle_ack(msg)
        elif t == "visual_nack":
            self.visual_controller.handle_nack(msg)

    async def _ui_handler(self, ws):
        self.ui_clients.add(ws)
        print(f"[UI] frontend connected ({len(self.ui_clients)} client(s))")
        try:
            await ws.send(json.dumps(self._hello(), ensure_ascii=False))
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except Exception:
                    continue
                if isinstance(msg, dict):
                    await self._on_ui_message(msg)
        except ConnectionClosed:
            pass
        finally:
            self.ui_clients.discard(ws)
            print(f"[UI] frontend disconnected ({len(self.ui_clients)} client(s))")

    def _compute_state(self, now):
        if not self.session_active:
            return "offline"
        pb = self.playback
        if pb.primed or pb.fifo.n > 0:
            self.thinking_until = 0.0
            return "speaking"
        if self.mic.speaking and not self.muted:
            return "hearing"
        if now < self.thinking_until or self.task_queue.has_active_or_pending():
            return "thinking"
        return "idle"

    async def ui_task(self):
        """~20 Hz: derive robot state, push live levels to the frontend."""
        was_hearing = False
        while True:
            await asyncio.sleep(0.05)
            now = time.monotonic()
            hearing = self.mic.speaking
            if was_hearing and not hearing and not self.muted:
                self.thinking_until = now + 15.0
            was_hearing = hearing
            state = self._compute_state(now)
            if state != self._ui_state:
                self._ui_state = state
                self.emit({"type": "state", "state": state, "muted": self.muted})

            if self.mic.speaking:
                self.last_speech_time = now

            # 2 Minutes (120s) Silence -> Auto History Reset
            silence_duration = now - self.last_speech_time
            if silence_duration >= 120.0 and (self.history or self.last_turn["user"] or self.last_turn["ai"]):
                print("\n[AUTO-RESET] User silent for 2 minutes. Automatically clearing visitor conversation history.", flush=True)
                self.new_visitor()
            if self.ui_clients:
                r = self.mic.last
                self.emit({
                    "type": "levels",
                    "mic": min(1.0, r.rms / 32768.0 * 8.0),
                    "ai": min(1.0, self.playback.level / 32768.0 * 5.0),
                    "rms": int(r.rms),
                    "thr": int(self.mic.threshold()),
                    "barge_thr": int(r.thr) if self.playback.active() else int(max(self.cfg.BARGE_MIN_RMS, self.mic.threshold())),
                    "floor": int(self.mic.noise_floor),
                    "far": int(r.far_peak),
                    "gate": bool(self.mic.speaking),
                    "ai_active": bool(self.playback.active()),
                    "r_est": round(self.mic.r_est, 3),
                    "underruns": self.playback.underruns,
                })

    # ---------------- connect / run ----------------
    def _build_config(self):
        c = self.cfg
        screen_ctx = "\n\n" + format_screen_state_prompt()
        sys_text = (
            SYSTEM_PROMPT
            + screen_ctx
            + (build_memory_text(self.history) if c.HISTORY_MODE == "system" else "")
        )
        kwargs = dict(
            response_modalities=["AUDIO"],
            system_instruction=types.Content(parts=[types.Part.from_text(text=sys_text)]),
            tools=self._build_tools(),
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                    prefix_padding_ms=c.VAD_PREFIX_MS,
                    silence_duration_ms=c.VAD_SILENCE_MS,
                )
            ),
            input_audio_transcription={},
            output_audio_transcription={},
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=c.VOICE))),
        )
        if c.HISTORY_MODE == "client":
            kwargs["history_config"] = types.HistoryConfig(initial_history_in_client_content=True)
        if c.USE_CONTEXT_COMPRESSION:
            kwargs["context_window_compression"] = types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow())
        return types.LiveConnectConfig(**kwargs)

    async def run(self):
        self.loop = asyncio.get_running_loop()
        self.mic_q = asyncio.Queue()
        self.reset_event = asyncio.Event()
        self._ws_send_lock = asyncio.Lock()

        self._open_streams()
        self._start_hotkeys()
        if self.cfg.UI:
            if ws_serve is None:
                print("[WARN] websockets>=13 required for the frontend link: pip install -U websockets")
            else:
                try:
                    self.ui_server = await ws_serve(self._ui_handler, self.cfg.UI_HOST, self.cfg.UI_PORT)
                    print(f"[UI] Frontend link listening on ws://{self.cfg.UI_HOST}:{self.cfg.UI_PORT}")
                except OSError as e:
                    print(f"[WARN] Could not open UI port {self.cfg.UI_PORT}: {e}")
            self._ui_task = asyncio.create_task(self.ui_task())
        print("\n[LIVE] Ready. Speak any time. Ctrl+C to stop.\n")
        try:
            running = True
            while running:
                self._reset_turn()
                self.drop_until = 0.0
                while not self.mic_q.empty():
                    self.mic_q.get_nowait()
                print(f"\n[INFO] Connecting to {self.cfg.MODEL_ID}...")
                self._set_conn("connecting")
                try:
                    config = self._build_config()
                    async with self.client.aio.live.connect(model=self.cfg.MODEL_ID, config=config) as session:
                        self._active_session = session
                        if self.cfg.HISTORY_MODE == "client" and self.history:
                            turns = [types.Content(role=h["role"], parts=[types.Part.from_text(text=h["text"])])
                                     for h in self.history[-20:]]
                            await session.send_client_content(turns=turns, turn_complete=False)
                        print(f"[INFO] Connected. History turns loaded: {len(self.history)}")
                        self.session_active = True
                        self._set_conn("ready")
                        try:
                            async with asyncio.TaskGroup() as tg:
                                tg.create_task(self.receive_from_gemini(session))
                                tg.create_task(self.send_mic(session))
                                tg.create_task(self.debug_task())
                                tg.create_task(self.reset_watcher())
                        finally:
                            self.session_active = False
                            self._active_session = None
                            self.task_queue.clear(reason="session_ended", silent=True)
                except* ResetSession:
                    self._set_conn("reset")
                    print("[INFO] Session reset for new visitor.")
                except* (ConnectionClosed, TimeoutError) as eg:
                    self._set_conn("reconnecting")
                    print(f"\n[WARN] Connection dropped ({eg.exceptions[0]}). Reconnecting in 1s...")
                    await asyncio.sleep(1)
                except* Exception as eg:
                    for exc in eg.exceptions:
                        traceback.print_exception(exc)
                    self._set_conn("reconnecting")
                    print("\n[ERROR] Unexpected error. Retrying in 2s...")
                    await asyncio.sleep(2)
        finally:
            if self._ui_task:
                self._ui_task.cancel()
            if self.ui_server is not None:
                self.ui_server.close()
            self._close_streams()


# =====================================================================================
# CLI
# =====================================================================================
def _dev(v):
    if v is None:
        return None
    return int(v) if str(v).isdigit() else v


def main():
    p = argparse.ArgumentParser(description="Expo voice receptionist (Gemini Live)")
    p.add_argument("--list-devices", action="store_true", help="show audio devices and exit")
    p.add_argument("--in-device", help="mic device index or name")
    p.add_argument("--out-device", help="speaker device index or name")
    p.add_argument("--sens", type=float, help="mic sensitivity multiplier (default 1.0)")
    p.add_argument("--agc", action="store_true", help="enable automatic gain control")
    p.add_argument("--no-aec", action="store_true", help="disable echo cancellation")
    p.add_argument("--ns", type=int, choices=[-1, 0, 1, 2, 3], help="noise suppression level (-1 = off)")
    p.add_argument("--no-gate", action="store_true", help="disable the voice gate")
    p.add_argument("--delay-ms", type=int, help="force AEC delay hint (ms)")
    p.add_argument("--extra-delay-ms", type=int, help="add to the automatic AEC delay hint")
    p.add_argument("--barge-min-rms", type=float, help="min mic level to interrupt by voice (default 900)")
    p.add_argument("--barge-margin", type=float, help="echo margin multiplier (default 2.0; higher = harder to interrupt)")
    p.add_argument("--vad-silence-ms", type=int, help="end-of-speech silence for Gemini (default 900)")
    p.add_argument("--history-mode", choices=["system", "client"])
    p.add_argument("--model")
    p.add_argument("--debug", action="store_true", help="print level/threshold line twice a second")
    p.add_argument("--hotkeys", action="store_true", help="enable global hotkeys (needs pynput)")
    p.add_argument("--no-ui", action="store_true", help="do not start the frontend WebSocket server")
    p.add_argument("--ui-host", help="frontend WebSocket host (default localhost; 0.0.0.0 for LAN)")
    p.add_argument("--ui-port", type=int, help="frontend WebSocket port (default 8765)")
    a = p.parse_args()

    if a.list_devices:
        print(sd.query_devices())
        return

    load_saved_settings()
    if a.in_device is not None:
        Cfg.IN_DEVICE = _dev(a.in_device)
    if a.out_device is not None:
        Cfg.OUT_DEVICE = _dev(a.out_device)
    if a.sens is not None:
        Cfg.SENSITIVITY = a.sens
    if a.agc:
        Cfg.AGC = True
    if a.no_aec:
        Cfg.AEC = False
    if a.ns is not None:
        Cfg.NS_LEVEL = a.ns
    if a.no_gate:
        Cfg.GATE = False
    if a.delay_ms is not None:
        Cfg.DELAY_MS = a.delay_ms
    if a.extra_delay_ms is not None:
        Cfg.EXTRA_DELAY_MS = a.extra_delay_ms
    if a.barge_min_rms is not None:
        Cfg.BARGE_MIN_RMS = a.barge_min_rms
    if a.barge_margin is not None:
        Cfg.BARGE_MARGIN = a.barge_margin
    if a.vad_silence_ms is not None:
        Cfg.VAD_SILENCE_MS = a.vad_silence_ms
    if a.history_mode:
        Cfg.HISTORY_MODE = a.history_mode
    if a.model:
        Cfg.MODEL_ID = a.model
    if a.debug:
        Cfg.DEBUG = True
    if a.hotkeys:
        Cfg.HOTKEYS = True
    if a.no_ui:
        Cfg.UI = False
    if a.ui_host:
        Cfg.UI_HOST = a.ui_host
    if a.ui_port:
        Cfg.UI_PORT = a.ui_port

    try:
        asyncio.run(LiveVoiceChat(Cfg).run())
    except KeyboardInterrupt:
        print("\n[INFO] Stopped by user.")


if __name__ == "__main__":
    main()