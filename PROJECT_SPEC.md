# PROJECT SPEC: "VaidyaVani" — Low-Latency Vernacular Voice Triage Assistant

> **Instructions to Codex:** This file is the single source of truth. Read it fully before writing code. Build in the order given in Section 14. Do not add features outside this spec. Do not skip the "Definition of Done" checks. When a decision is ambiguous, choose the simplest option that keeps the demo working. The project name is a placeholder and lives in one config constant.

---

## 0. Context

- **Event:** 8-hour college department hackathon. Every team has a different problem statement. We win on **polish, safety design, measurable proof, and a flawless live demo**, not on feature count.
- **Problem statement (verbatim):** *"Low-Latency Vernacular Voice Assistant for Rural Healthcare Triage. Create a voice-first symptom checker and triage assistant capable of understanding code-mixed regional Indian languages (e.g., Kanglish, Hinglish, or Tanglish) and outputting structured clinical notes in English for a doctor."*
- **Primary language (set via config):** `PRIMARY_LANG=hinglish` (alternatives: `kanglish`, `tanglish`). Everything language-specific lives in `backend/languages/<lang>.yaml`. Code must never hardcode a language.
- **Pitch line:** *"We don't replace the doctor. We save the first five minutes of every consultation and catch emergencies in the first ten seconds."*

## 1. What makes this stand out (build these deliberately)

Most teams on this PS will build: mic → STT → LLM → text summary. That is the baseline. We differentiate on eight things. **Must-haves are marked ★.**

| # | Differentiator | What judges see |
|---|---|---|
| ★1 | **Deterministic red-flag engine that overrides the LLM** (rules are auditable, LLM can only *escalate* urgency, never downgrade) | Safety-first design; doctors love this |
| ★2 | **Evidence-grounded extraction**: every extracted field carries the patient's verbatim quote | Trust and verifiability; kills the "LLM hallucination" objection |
| ★3 | **Adaptive voice follow-ups** (max 5, one at a time, only for missing clinically important fields) in the patient's own language | A real triage flow, not a one-shot summary |
| ★4 | **Live latency panel** (VAD→STT→LLM→TTS ms per turn, p50/p95) | "Low-latency" is in the title; we prove it with numbers |
| ★5 | **Doctor dashboard**: urgency-sorted queue, SOAP note, red-flag audit trail, transcript side-by-side, uncertainty flags, doctor confirm/edit | Makes the output tangible and shows doctor-in-the-loop |
| ★6 | **Code-mix normalization glossary** (romanized + native-script regional symptom terms → canonical English clinical terms) | Directly attacks the "code-mixed" core of the PS |
| 7 | **Evaluation harness** with 20+ hand-labeled code-mixed utterances; reports field-level accuracy and red-flag recall | Hard numbers on a slide; almost no team will have this |
| 8 | **Patient-side read-back + simple advice** in their language, plus "go to hospital if…" safety net | Completes the loop for the patient |

**Stretch (only after hour 5 if everything works):** ABDM/FHIR-style JSON export, printable PDF note, offline text-fallback mode, second language, health-worker (ASHA-assisted) mode toggle.

## 2. Non-goals (do NOT build)

Authentication, user accounts, payments, real EHR integration, diagnosis or disease prediction, drug prescriptions or dosages, more than one language at demo time, native mobile apps, Docker/K8s, microservices, fine-tuning models. If tempted, re-read this list.

## 3. Safety and ethics rules (hard constraints in code and UI)

1. The system is a **scribe and triage aid**. It never states a diagnosis, never names a drug or dose, never tells the patient they are "fine".
2. **Red-flag rules are deterministic Python.** Final urgency = `max(rule_urgency, llm_urgency)`. The LLM cannot lower a rule-triggered level.
3. **No invented data.** Unstated fields are `null`. The LLM prompt forbids inference beyond what was said.
4. Every extracted clinical field must include `evidence` (verbatim substring from the transcript). A post-validation step **drops or flags any field whose evidence is not a substring of the transcript** (fuzzy match allowed after normalization).
5. Emergency response is spoken immediately in the patient's language: go to the nearest hospital / call 108 (India ambulance). Wording is in `languages/<lang>.yaml`, written conservatively.
6. Show a consent and disclaimer screen at start. Audio is **not stored**; only transcripts and structured notes are kept, and a "Delete session" button exists.
7. Doctor must click **Confirm** (or edit) before a note is marked reviewed. Unreviewed notes show a visible "AI-generated, unreviewed" badge.
8. Disclaimer text in UI footer: "Decision-support tool. Not a diagnosis. A qualified clinician must review."

## 4. Tech stack (fixed; do not debate)

| Layer | Choice | Notes |
|---|---|---|
| Backend | Python 3.11, FastAPI, Uvicorn, `websockets`, Pydantic v2, `httpx` (async), `pyyaml`, `rapidfuzz` | One process |
| Storage | SQLite via `sqlite3` or SQLModel; WAL mode | Single file `data/triage.db` |
| Frontend | React + Vite + TypeScript + Tailwind | Two routes: `/patient` and `/doctor`. No router lib needed beyond `react-router-dom` |
| Browser VAD | `@ricky0123/vad-web` (Silero VAD in browser) | Detects end of speech client-side; sends one audio blob per utterance |
| STT | **Sarvam AI Saaras** (primary) via REST; `faster-whisper`/OpenAI Whisper as fallback | Behind `STTProvider` interface |
| LLM | **One** fast model with JSON output, via `LLMProvider` interface | Provider chosen by env (`LLM_PROVIDER`) |
| TTS | **Sarvam Bulbul** (primary); browser `speechSynthesis` as fallback | Behind `TTSProvider` interface |
| Charts | Recharts (latency panel) | Keep it small |

### Provider abstraction (mandatory)

All external services sit behind interfaces so we can swap in 30 seconds if a key fails or Wi-Fi dies:

```python
# backend/providers/base.py
class STTProvider(Protocol):
    async def transcribe(self, audio_bytes: bytes, mime: str, lang_hint: str) -> STTResult: ...
class LLMProvider(Protocol):
    async def complete_json(self, system: str, messages: list[dict], schema: dict, max_tokens: int) -> dict: ...
class TTSProvider(Protocol):
    async def synthesize(self, text: str, lang: str) -> TTSResult: ...  # returns audio bytes + mime
```

Implementations required: `SarvamSTT`, `WhisperSTT`, `MockSTT` (returns canned transcripts keyed by audio filename or sent text), `SarvamTTS`, `BrowserTTS` (returns a flag telling the client to speak), `MockTTS`, plus one `LLMProvider` per chosen vendor and a `MockLLM` that returns pre-recorded JSON for the demo scenarios. **`DEMO_MODE=true` switches all providers to Mock** so the demo cannot fail offline.

## 5. Repository layout

```
vaidyavani/
├── PROJECT_SPEC.md
├── .env.example
├── README.md
├── backend/
│   ├── main.py                    # FastAPI app, WS endpoints, CORS
│   ├── config.py                  # env + constants
│   ├── models.py                  # Pydantic schemas (Section 7)
│   ├── orchestrator.py            # Triage state machine (Section 8)
│   ├── redflags.py                # Deterministic engine (Section 9)
│   ├── normalize.py               # Glossary normalization (Section 10)
│   ├── extraction.py              # LLM extraction + evidence validation
│   ├── soap.py                    # SOAP note generation
│   ├── metrics.py                 # Per-turn timers, p50/p95
│   ├── db.py                      # SQLite helpers
│   ├── providers/
│   │   ├── base.py
│   │   ├── sarvam.py              # STT + TTS
│   │   ├── whisper_stt.py
│   │   ├── llm_<vendor>.py
│   │   └── mock.py
│   ├── languages/
│   │   ├── hinglish.yaml
│   │   ├── kanglish.yaml
│   │   └── tanglish.yaml
│   ├── prompts/
│   │   ├── extract_and_ask.md
│   │   ├── soap_note.md
│   │   └── patient_summary.md
│   └── eval/
│       ├── utterances.jsonl       # 20+ labeled cases
│       └── run_eval.py            # prints accuracy table + red-flag recall
├── frontend/
│   └── src/
│       ├── pages/Patient.tsx
│       ├── pages/Doctor.tsx
│       ├── components/{MicButton,TranscriptView,UrgencyBadge,SoapCard,RedFlagAudit,LatencyPanel,QueueList,EvidenceChip}.tsx
│       ├── lib/{ws.ts,audio.ts,vad.ts}
│       └── i18n/ui_strings.ts     # UI labels in patient language + English
└── demo/
    ├── scenarios.json             # scripted demo cases for MockLLM/MockSTT
    └── backup_demo.mp4            # recorded fallback (added by team at hour 6)
```

## 6. Environment variables (`.env.example`)

```
DEMO_MODE=false
PRIMARY_LANG=hinglish            # hinglish | kanglish | tanglish
STT_PROVIDER=sarvam              # sarvam | whisper | mock
TTS_PROVIDER=sarvam              # sarvam | browser | mock
LLM_PROVIDER=                    # set per vendor chosen
SARVAM_API_KEY=
LLM_API_KEY=
LLM_MODEL=
LLM_MODEL_FAST=                  # optional smaller model for follow-up turns
LLM_MODEL_NOTE=                  # optional stronger model for final SOAP note
OPENAI_API_KEY=                  # only if Whisper fallback via API
MAX_FOLLOWUPS=5
SESSION_TTL_MIN=60
```

Never commit `.env`. Load via `python-dotenv`.

## 7. Data schemas (Pydantic v2; implement exactly)

```python
class Evidence(BaseModel):
    quote: str                      # verbatim substring from transcript
    turn: int

class Symptom(BaseModel):
    name: str                       # canonical English, e.g. "chest pain"
    verbatim_term: str | None       # patient's own word, e.g. "seene mein dard"
    duration: str | None            # "2 days"
    onset: str | None               # "sudden" | "gradual" | None
    severity: int | None            # 1-10, only if patient gave a number or clear scale
    site: str | None
    character: str | None           # "pressure", "burning", ...
    evidence: list[Evidence]

class History(BaseModel):
    conditions: list[str] = []
    medications: list[str] = []
    allergies: list[str] = []
    pregnancy: Literal["yes","no","unknown","not_applicable"] = "unknown"

class Demographics(BaseModel):
    age_years: float | None
    sex: Literal["male","female","other"] | None
    is_infant: bool = False          # < 1 year
    is_child_under5: bool = False

class Extraction(BaseModel):
    chief_complaint: str | None
    symptoms: list[Symptom] = []
    associated: list[str] = []       # canonical English
    negatives: list[str] = []        # explicitly denied symptoms
    history: History = History()
    demographics: Demographics = Demographics()
    missing_fields: list[str] = []   # ordered by clinical importance
    uncertainty_notes: list[str] = []# e.g. "duration vague: 'kuch din'"
    llm_urgency: Literal["ROUTINE","URGENT","EMERGENCY"] = "ROUTINE"

class RedFlagHit(BaseModel):
    rule_id: str
    category: str                    # cardiac | stroke | respiratory | obstetric | pediatric | sepsis | other
    urgency: Literal["URGENT","EMERGENCY"]
    matched_terms: list[str]
    matched_in: Literal["transcript","extraction"]
    rationale: str                   # human-readable, for audit trail

class TurnMetrics(BaseModel):
    turn: int
    vad_end_to_send_ms: int | None
    stt_ms: int
    redflag_ms: int
    llm_ms: int
    tts_ms: int
    server_total_ms: int             # audio received -> TTS audio sent
    perceived_ms: int | None         # client: end of speech -> first audio sample played

class Session(BaseModel):
    id: str
    created_at: datetime
    lang: str
    state: str
    turns: list[dict]                # {role, text, text_en, ts}
    extraction: Extraction
    red_flags: list[RedFlagHit]
    final_urgency: Literal["ROUTINE","URGENT","EMERGENCY"]
    soap: SoapNote | None
    metrics: list[TurnMetrics]
    reviewed: bool = False
    doctor_edits: dict | None = None
```

`SoapNote`: `subjective`, `objective` (state "No vitals measured" unless provided; do not invent), `assessment` (**must be framed as "Triage impression / considerations for clinician", never a diagnosis**), `plan` (**limited to "Suggested clinician follow-up questions / examinations to consider"**, never drugs), `urgency`, `red_flag_summary`, `uncertainty_flags`, `generated_at`.

## 8. Conversation flow (explicit state machine)

States: `CONSENT → LANG → CHIEF_COMPLAINT → FOLLOWUP_LOOP → CONFIRM → DONE`, plus an interrupt state `EMERGENCY` reachable from any state after a red-flag hit.

```
CONSENT        : patient taps "I agree" (voice or button). Greeting spoken in patient language.
CHIEF_COMPLAINT: ask "What is troubling you?" (spoken). Capture first utterance.
FOLLOWUP_LOOP  : repeat up to MAX_FOLLOWUPS:
                   1. STT -> normalize -> red-flag scan on transcript (instant)
                   2. LLM call: update Extraction + choose next question
                   3. red-flag scan on Extraction
                   4. if EMERGENCY -> state=EMERGENCY (interrupt)
                   5. speak next question; stop loop when no high-priority missing fields
CONFIRM        : read back a 2-3 sentence summary in patient language; ask "Is this correct?"
                   yes -> DONE ; no -> take correction, update extraction, re-confirm once
DONE           : generate SOAP note (stronger model), patient summary + advice, push to doctor dashboard
EMERGENCY      : speak emergency message immediately (do not wait for LLM), push flashing alert to dashboard,
                 then continue collecting minimal info (age, pregnancy, location landmark) in background.
```

**Follow-up priority order** (ask only if missing and relevant; one question per turn, short, in simple spoken language):
1. Duration/onset 2. Severity (offer a simple scale: "1 to 10") 3. Fever 4. Key associated symptoms for the complaint (e.g., chest pain → sweating, breathlessness, arm/jaw pain) 5. Age and sex (if unknown) 6. Pregnancy (females 12–50 only) 7. Known conditions (diabetes, BP, asthma, heart) 8. Current medicines and allergies.

Rules: never ask a question already answered; never ask more than `MAX_FOLLOWUPS`; if STT confidence is low or transcript is empty, ask the patient to repeat (this does **not** count against the limit); if the patient interrupts or says "stop", go straight to CONFIRM.

## 9. Red-flag engine (`redflags.py`)

- Pure Python, no network, runs in < 5 ms. Runs **twice per turn**: (a) on the normalized raw transcript the instant STT returns (parallel to the LLM call), (b) on the structured extraction after the LLM returns.
- Rules are data-driven from `backend/redflags_rules.yaml` (create it) so a clinician can review them without touching code. Each rule: `id`, `category`, `urgency`, `all_of` (sets of canonical symptom concepts), `any_of`, `requires_context` (e.g., `pregnant`, `infant`), `rationale`.
- Matching uses canonical concept IDs after normalization (Section 10), so "seene mein dard", "ede novu", "nenju vali", and "chest pain" all map to `chest_pain`.
- Negation handling: if a concept appears in `negatives` or the transcript has a nearby negation token from the language file ("nahi", "illa", "illai"), do not fire.

Starter rule set (extend carefully; keep conservative; **ask a doctor or medical-student friend to review before the demo and mention this in the pitch**):

```yaml
- id: CARD-01
  category: cardiac
  urgency: EMERGENCY
  all_of: [chest_pain]
  any_of: [sweating, left_arm_pain, jaw_pain, breathlessness, nausea_vomiting, fainting]
  rationale: "Chest pain with autonomic/radiating features: possible acute coronary syndrome."
- id: STRK-01
  category: stroke
  urgency: EMERGENCY
  any_of: [facial_droop, slurred_speech, sudden_one_sided_weakness, sudden_vision_loss]
  rationale: "FAST-type stroke warning sign."
- id: RESP-01
  category: respiratory
  urgency: EMERGENCY
  all_of: [breathlessness]
  any_of: [bluish_lips, cannot_speak_full_sentences, chest_pain, severe_wheeze]
  rationale: "Severe respiratory distress indicators."
- id: OBS-01
  category: obstetric
  urgency: EMERGENCY
  requires_context: [pregnant]
  any_of: [vaginal_bleeding, severe_headache_blurred_vision, seizure, reduced_fetal_movement, severe_abdominal_pain]
  rationale: "Obstetric danger sign."
- id: PED-01
  category: pediatric
  urgency: EMERGENCY
  requires_context: [child_under5]
  any_of: [seizure, unable_to_drink_or_feed, persistent_vomiting, lethargy, fast_breathing]
  rationale: "WHO IMCI-style general danger sign."
- id: PED-02
  category: pediatric
  urgency: URGENT
  requires_context: [infant]
  all_of: [fever]
  rationale: "Fever in an infant needs prompt clinical evaluation."
- id: GEN-01
  category: other
  urgency: EMERGENCY
  any_of: [unconscious, seizure, severe_bleeding, poisoning_or_overdose, suicidal_thoughts, snake_bite]
  rationale: "Immediate life threat."
- id: GEN-02
  category: sepsis
  urgency: URGENT
  all_of: [high_fever]
  any_of: [confusion, rigors, very_fast_heartbeat, cannot_urinate]
  rationale: "Possible sepsis-type presentation."
- id: DIAB-01
  category: other
  urgency: URGENT
  requires_context: [diabetes]
  any_of: [excessive_thirst_vomiting, fruity_breath, confusion, very_low_sugar_symptoms]
  rationale: "Possible diabetic emergency."
```

Output of the engine: `list[RedFlagHit]` including `matched_terms` and `rationale` (this populates the **audit trail** shown on the doctor dashboard: "Rule CARD-01 fired because patient said 'seene mein dard' + 'paseena'").

## 10. Code-mix normalization (`normalize.py` + `languages/*.yaml`)

Pipeline per transcript: Unicode NFKC → lowercase → strip punctuation → transliteration-variant folding (e.g., `dard|dardh|दर्द`) → glossary lookup (longest-match first) → fuzzy match (`rapidfuzz`, threshold ≥ 88) for STT spelling drift → emit list of `(canonical_concept, matched_span)`.

Each language file contains:
```yaml
lang_code: hi-IN                    # Sarvam language code (kn-IN, ta-IN for the others)
greeting: "..."                     # spoken greeting
emergency_message: "..."            # conservative, spoken immediately
negation_tokens: [nahi, nahin, na, mat]
glossary:
  chest_pain: ["seene mein dard", "chhati mein dard", "सीने में दर्द", "chest pain", "chest mein dard"]
  breathlessness: ["saans phoolna", "saans lene mein dikkat", "सांस फूलना", "breathless"]
  fever: ["bukhar", "bukhaar", "बुखार", "tez bukhar"]
  ...
followup_templates:                 # fallback questions if LLM fails
  duration: "..."
  severity: "..."
```

**Seed glossary for all three languages (extend to 60+ concepts per primary language; romanized AND native script):**

| Concept | Hinglish | Kanglish (Kannada) | Tanglish (Tamil) |
|---|---|---|---|
| chest_pain | seene mein dard, chhati dard | ede novu, ede hatra novu | nenju vali, maarbu vali |
| breathlessness | saans phoolna, saans nahi aa rahi | usiraata tondare, usiru kattide | moochu thinaral, moochu vaanguthu |
| fever | bukhar | jwara | kaichal, suram |
| headache | sar dard | tale novu | thalai vali |
| stomach_pain | pet dard | hotte novu | vayiru vali |
| vomiting | ulti | vaanti | vaanthi |
| diarrhea | dast, patle dast | bhedi | vayiru pokku |
| cough | khansi | kemmu | irumal |
| dizziness | chakkar | talle suttu | thalai suthal |
| weakness | kamzori | neerasa, dourbalya | sorvu, ayarchi |
| sweating | paseena | bemarsu | viyarvai |
| joint_pain | jodon mein dard | kaalu novu, mutti novu | moottu vali |

> **Team task:** a native speaker must verify and extend the glossary for the chosen primary language **before hour 2**. Treat the table above as a starting seed, not ground truth.

## 11. Prompts (`backend/prompts/`)

### 11.1 `extract_and_ask.md` (single LLM call per turn; returns JSON only)

System prompt requirements:
- Role: "You are a clinical intake scribe for rural healthcare triage. You are NOT a doctor. You never diagnose, never suggest drugs."
- Input: current `Extraction` JSON, full transcript so far (with turn numbers), `lang`, glossary hints from `normalize.py`, list of already-asked questions, remaining follow-up budget.
- Output (strict JSON, no markdown fences): `{ "extraction": <Extraction>, "next_action": "ASK" | "CONFIRM", "next_question_patient_lang": str, "next_question_en": str, "target_field": str }`
- Rules: (1) set unstated fields to `null`; (2) every symptom needs `evidence` quotes copied **verbatim** from the transcript; (3) put vague phrasing in `uncertainty_notes` (e.g., "kuch din" ⇒ duration unclear); (4) ask exactly ONE question, at most 12 words, spoken-language register, no medical jargon; (5) never repeat an asked question; (6) use `CONFIRM` when budget is exhausted or critical fields are filled; (7) `llm_urgency` may only be your honest estimate and will be overridden upward by rules.
- Include **8 few-shot examples** in the chosen language, covering: simple fever+cough; vague duration; negation ("bukhar nahi hai"); mixed-script input; elderly with chest pain; child with diarrhea; pregnancy bleeding; patient self-corrects ("nahi nahi, teen din nahi, do din"). The team will write these; leave a clearly marked `TODO_TEAM` block and ship working defaults.

### 11.2 `soap_note.md` (final call, stronger model)
Produce an **English** SOAP note from the final `Extraction` + transcript. S = chief complaint and HPI in clinical English; O = "No vitals or examination available (voice intake only)" unless data was given; A = **triage impression and considerations only**, phrased "Findings consistent with… / clinician to evaluate for…"; P = **suggested clinician follow-up questions and examinations**, no drugs, no doses. Append: red-flag summary with rule IDs, uncertainty flags, and "Missing information" list. Keep under 250 words.

### 11.3 `patient_summary.md`
In the patient's language, simple words (grade-5 level), 4 lines max: what we understood, what happens next (doctor will see you), and **"Go to hospital immediately if…"** warning signs relevant to the complaint. No drug names.

## 12. Backend API and WebSocket protocol

### REST
- `GET /api/health` → `{ok:true, provider_status:{stt,llm,tts}}`
- `GET /api/sessions` → queue sorted by urgency (EMERGENCY > URGENT > ROUTINE), then wait time
- `GET /api/sessions/{id}` → full session
- `POST /api/sessions/{id}/review` → `{confirmed:bool, edits:{...}}`
- `DELETE /api/sessions/{id}`
- `GET /api/sessions/{id}/export.json` → FHIR-style bundle (stretch)
- `GET /api/metrics/summary` → p50/p95 for each stage across sessions

### WebSocket `/ws/patient/{session_id}`
Client → server messages:
```json
{"type":"start","lang":"hinglish"}
{"type":"audio","mime":"audio/wav","data_b64":"...","t_speech_end":1731900000123}
{"type":"text","text":"..."}                 // text fallback / testing
{"type":"client_metric","turn":2,"perceived_ms":1480}
{"type":"end"}
```
Server → client messages:
```json
{"type":"state","state":"FOLLOWUP_LOOP"}
{"type":"transcript","role":"patient","text":"...","text_en":"..."}
{"type":"assistant","text":"...","audio_b64":"...","mime":"audio/mpeg","use_browser_tts":false}
{"type":"emergency","message":"...","audio_b64":"..."}
{"type":"metrics","turn":2,"stt_ms":410,"llm_ms":620,"tts_ms":300,"server_total_ms":1390}
{"type":"done"}
{"type":"error","code":"STT_FAIL","fallback":"text"}
```

### WebSocket `/ws/doctor`
Server pushes: `session_created`, `session_updated` (partial extraction + urgency), `emergency_alert`, `note_ready`. Dashboard updates **live while the patient is still talking**.

## 13. Latency design (target: **< 2.0 s from end of speech to first reply audio**, p50)

Budget: VAD end-of-speech ≤ 300 ms → upload ≤ 100 ms → STT ≤ 500 ms → LLM ≤ 700 ms → TTS first audio ≤ 400 ms.

Implementation rules:
1. Client-side VAD (Silero) cuts the utterance; send one blob (16 kHz mono WAV or webm/opus). No server-side chunk streaming in the MVP.
2. Persistent `httpx.AsyncClient` with HTTP/2 and keep-alive; warm all providers at startup with a dummy call.
3. Run red-flag scan on the transcript **concurrently** (`asyncio.gather`) with the LLM call; if an emergency fires, **cancel** the pending normal reply and speak the emergency message.
4. One LLM call per turn returns both the extraction update and the next question. Use the fast model for turns, the strong model only for the final SOAP.
5. Keep prompts short: send only the current extraction JSON + last 4 turns + glossary hits, not the full history, once past turn 3.
6. Pre-synthesize and cache TTS audio for fixed phrases (greeting, emergency message, standard questions like duration/severity) at startup in `data/tts_cache/`.
7. Stream TTS if the provider supports it; otherwise split on first sentence and send it as soon as it is ready.
8. **Instrument everything** via `metrics.py` using `time.perf_counter()`; the client also reports `perceived_ms`.
9. Stretch: Sarvam realtime/streaming STT over WebSocket to cut STT latency further. Only attempt after the end-to-end flow is stable.

## 14. Build order with acceptance criteria (follow strictly)

| Phase | Build | Definition of Done |
|---|---|---|
| 1 | Repo scaffold, config, providers interfaces, Mock providers, `/api/health` | `DEMO_MODE=true` runs backend + frontend; health returns ok |
| 2 | Patient page: consent screen, big mic button, VAD, WebSocket, transcript view, audio playback | Speak → transcript appears from MockSTT; text fallback input works |
| 3 | Real `SarvamSTT` + language yaml + `normalize.py` | The 20-utterance set transcribes; normalization returns correct concepts for ≥ 90% |
| 4 | `extraction.py` + prompt + evidence validation | Valid `Extraction` JSON on all test utterances; fields with non-substring evidence are dropped |
| 5 | Orchestrator state machine + follow-ups + `SarvamTTS` + `BrowserTTS` fallback | Full conversation completes in ≤ 6 turns, one question at a time |
| 6 | **End-to-end run (target: by hour 5)** Doctor page showing live session + SOAP | One routine case flows patient → doctor with SOAP note |
| 7 | Red-flag engine + audit trail + emergency interrupt + flashing alert | Chest pain + sweating utterance triggers EMERGENCY **before** the LLM replies; audit shows rule ID |
| 8 | Latency panel + `/api/metrics/summary` | Per-turn stacked bar and live p50/p95 displayed |
| 9 | Eval harness `run_eval.py` | Prints table: field-level precision/recall, urgency accuracy, **red-flag recall (target 100%)** |
| 10 | Polish: urgency-sorted queue, evidence chips, doctor Confirm/Edit, uncertainty flags, empty/error states, mobile-responsive patient page | Looks good on a phone and projector (dark text on light bg, large type) |
| 11 | Demo mode scenarios + backup recording | `DEMO_MODE=true` replays the 3 scripted scenarios deterministically |

**Freeze features at hour 6. Hours 6–8 are for polish, rehearsal and slides only.**

## 15. Frontend specification

### Patient page (`/patient`)
- Voice-first, low-literacy friendly: one huge mic button, animated waveform while listening, large icons, the assistant's last question displayed as big text **and** spoken. Minimal reading required.
- Language chip (auto-set from config). "I agree" consent card with 2 short lines.
- Visible states: Listening / Understanding / Speaking. Pulsing red full-screen banner on EMERGENCY with large text and spoken message.
- Text-input fallback behind a small keyboard icon.
- Tiny latency chip ("Reply in 1.3 s") for the demo; hideable.

### Doctor page (`/doctor`)
- **Left:** queue list sorted by urgency with color-coded badges (red EMERGENCY, amber URGENT, green ROUTINE), patient age/sex, chief complaint, wait time. EMERGENCY items flash and play a short alert sound (with a mute toggle).
- **Center:** SOAP note card. Each symptom shown with an `EvidenceChip` (patient's verbatim quote + turn number); hover highlights the quote in the transcript.
- **Right:** raw transcript (original language) with English translation toggle; **Red-flag audit trail** (rule ID, matched terms, rationale); **Uncertainty flags** and **Missing information** lists; latency panel; Confirm / Edit / Delete buttons; "AI-generated, unreviewed" badge until confirmed.
- Print-friendly CSS for the SOAP note (stretch: PDF).

## 16. Evaluation harness (`backend/eval/`)

`utterances.jsonl` (≥ 20 lines; team writes with native phrasing; include 4 red-flag cases, 3 negation cases, 3 vague-duration cases, 2 mixed-script cases):
```json
{"id":"u01","text":"mujhe teen din se bukhar hai aur khansi bhi hai","expected":{"chief_complaint":"fever","symptoms":["fever","cough"],"duration":"3 days","urgency":"ROUTINE","red_flags":[]}}
{"id":"u02","text":"seene mein bahut dard hai aur paseena aa raha hai","expected":{"symptoms":["chest pain","sweating"],"urgency":"EMERGENCY","red_flags":["CARD-01"]}}
{"id":"u03","text":"bukhar nahi hai lekin sar dard hai do din se","expected":{"symptoms":["headache"],"negatives":["fever"],"duration":"2 days","urgency":"ROUTINE"}}
```
`run_eval.py` outputs a Markdown table: symptom precision/recall/F1, duration exact-match, negation accuracy, urgency accuracy, **red-flag recall**, and median/p95 latency. **Put this table on a slide.** Add a "failure analysis" bullet (what we got wrong and why), which signals maturity.

## 17. Demo mode and fallbacks

- `demo/scenarios.json` holds three scripted scenarios: (1) routine fever + cough, (2) **emergency chest pain with sweating**, (3) pregnant patient with bleeding or a child with diarrhea. In `DEMO_MODE`, MockSTT/MockLLM/MockTTS replay these with realistic delays so the UI behaves identically.
- A hidden hotkey (`Ctrl+Shift+D`) toggles demo mode live.
- Every provider failure must degrade gracefully: STT fail → text input; TTS fail → browser speech synthesis; LLM fail → template question from `followup_templates`; red-flag engine is local and always works.
- Log every external call duration and error to `logs/app.log`.

## 18. Code quality rules for Codex

- Type hints everywhere; Pydantic models for all payloads; `async` for I/O.
- Small modules, no god files. Unit tests (`pytest`) for `normalize.py`, `redflags.py`, evidence validation. Red-flag tests must include negation cases ("chest pain nahi hai" must NOT fire).
- No secrets in code. No `print` debugging in final code; use `logging`.
- Add a `Makefile` or `scripts` with `run-backend`, `run-frontend`, `eval`, `demo`.
- README: 6-step quickstart.

## 19. Pitch and demo script (5 minutes)

1. **Hook (20 s):** "In rural India, one health worker may see 80 patients a day, often with no doctor present. Patients speak in a mix of languages that every English-only system fails at."
2. **Demo 1, routine (60 s):** speak a code-mixed complaint; show spoken follow-ups, live doctor dashboard filling in, SOAP note, evidence chips, latency panel.
3. **Demo 2, emergency (45 s):** speak the chest-pain utterance; the red alert fires in under a second, with the audit trail naming the rule. **This is the wow moment.**
4. **Safety design (30 s):** "Rules decide emergencies, not the LLM. The LLM can only escalate. Every field has the patient's own words as evidence. A doctor confirms every note."
5. **Proof (30 s):** eval table (accuracy, red-flag recall) + latency p50/p95.
6. **Impact and roadmap (30 s):** minutes saved per patient × patients per day; ASHA worker deployment, offline on-device STT, ABDM/FHIR integration, more languages.

**Likely judge questions to prepare for:** liability (we never diagnose; doctor in loop), hallucination (evidence validation + null-if-unstated), accuracy in noisy rural settings (VAD, repeat prompts, low-confidence handling, and what the eval shows), privacy (no audio stored, delete button), offline (roadmap: on-device Whisper/Vosk), why not just a chatbot (state machine + deterministic safety layer + measurable latency).

## 20. Final checklist before the demo

- [ ] 3 scenarios run in both live mode and `DEMO_MODE`
- [ ] Tested with 5 different voices and a noisy room
- [ ] Mic permission works on the demo laptop/browser (HTTPS or `localhost` required)
- [ ] API credit balance checked; keys loaded; fallback providers tested
- [ ] Backup video recorded
- [ ] Eval table and latency numbers on slides
- [ ] Red-flag rules reviewed by a medical person
- [ ] Laptop volume, projector, and a Bluetooth/wired speaker tested
- [ ] Everyone knows who does what in the 5-minute pitch
