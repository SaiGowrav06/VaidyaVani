# Implementation status

## Initial mock-first milestone

- FastAPI health and session APIs, typed patient WebSocket messages, and a doctor WebSocket update stream.
- Local SQLite WAL storage with expiry, review, and deletion. Mock WAV inputs are held in memory.
- React/Vite/Tailwind patient consent and text intake, plus a live doctor queue with draft SOAP, transcript, synthetic English translations, evidence quotes, and review/delete actions.
- Three synthetic input fixtures. They exercise intake plumbing before clinical triage is implemented.

## Voice and manual intake

- Local mode records one microphone response at a time. The browser sends 16 kHz PCM WAV and faster-whisper returns a transcript from an explicitly prepared local model. Empty speech and transcription failures leave the intake open for retry.
- Local mode accepts manual submissions even when the voice model is absent. The doctor queue fetches immediately, uses WebSocket events for live updates, and polls as a fallback. It shows the original response in the transcript and draft.
- Local intake offers Hindi, Kannada, and Tamil. New voice intakes keep the original transcript and use Whisper's English translation in the draft when available. Existing recordings cannot be reprocessed because the app stores only text.
- Doctors can preview an English reply in the patient's language through local Ollama, edit its translation, and send it to that patient's intake tab. They can also enter the patient-language text themselves.

## Pending

- Browser Silero VAD. The current microphone flow uses tap-to-start and tap-to-send with a duration limit.
- Full clinical rule coverage and clinician/native-speaker validation, environment preflight, and general evidence validation.
- Clinical urgency, review editing in the browser, full latency instrumentation and evaluation, clinician/native-speaker validation, and demo rehearsal.

## Verification

- Implemented adaptive duration and pain-severity prompts, a confirmation round trip that preserves patient corrections, and an immediate emergency interrupt with patient messaging and clinician audit. Verified the fictional routine and emergency flows in the browser, including playback start with the local eSpeak NG runtime.

- Verified the editorial grid in Chromium at 360, 768, and 1440 px. The isolated demo ran from consent through intake, note editing and confirmation, and keyboard activation of an evidence quote. A mixed-script transcript containing a long unbroken string wrapped on mobile. The CSS includes a reduced-motion override, which was inspected in source rather than emulated in the browser.

- `python -m pytest -q` passed all five integration tests on Windows with Python 3.14 and again in a clean Python 3.11.9 environment. `python -m pip check` passed in the Python 3.11.9 environment.
- `npm.cmd --prefix frontend run build` passed TypeScript checks and the Vite production build.
- Voice and manual intake regression tests passed on Python 3.11.9. The voice WebSocket delivery test substitutes a controlled transcription result.
- The installed Whisper Small model passed checksum verification. With Hugging Face offline mode enabled and language auto-detection selected, the real model transcribed a generated English WAV and delivered the text to the doctor queue. Live browser microphone and code-mixed speech tests are pending.
- Ollama 0.40.16 runs locally from the official portable CPU build. Ollama verified the downloaded Gemma 3 4B model. A fictional doctor reply passed preview, approval, and delivery through the backend in Hindi, Kannada, and Tamil. The small smoke test does not establish clinical translation accuracy.
- Started both loopback servers in mock mode. The proxied health endpoint returned `ok: true`, and both UI routes returned HTTP 200. Interactive browser QA and a Wi-Fi-disconnected rehearsal remain pending.

Run the local text demo using the six steps in [README.md](README.md).
