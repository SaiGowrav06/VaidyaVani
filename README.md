# VaidyaVani

Windows-first voice intake and clinician review prototype for the hackathon. The current milestone uses fictional, scripted patient intakes with a local FastAPI backend and React interface.

## Six-step Windows quickstart

1. From the project root, create the Python 3.11 environment with `py -3.11 -m venv .venv` on first setup. If `.venv` already exists, run `.\.venv\Scripts\python.exe --version`. If it reports Python 3.11, proceed to step 2.
2. Install the backend dependencies with `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`.
3. Install the frontend dependencies with `npm.cmd --prefix frontend ci`.
4. Start the backend with `$env:DEMO_MODE = 'true'` followed by `.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`.
5. In a second PowerShell window, run `npm.cmd --prefix frontend run dev`. Open [Patient intake](http://localhost:5173/patient) and [Doctor queue](http://localhost:5173/doctor) in separate tabs.
6. Select a fictional scenario, consent, choose **Use scripted example**, and send it. For **Fever and cough**, answer or skip the follow-up, try **Correct something**, and then send the confirmed read-back. For **Chest pain and sweating**, the fictional emergency alert appears immediately and the doctor sees its rule audit. The demo alert has no call button.

## Local voice intake

Install the optional voice package and download the public multilingual model once. The [Whisper Small model](https://huggingface.co/Systran/faster-whisper-small) is MIT-licensed and requires about 486 MB for its files. No API key is required.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-voice.txt
.\.venv\Scripts\python.exe scripts/download_models.py
```

Stop an existing Uvicorn server with Ctrl+C. Then start it in local intake mode.

```powershell
$env:DEMO_MODE = 'false'
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Refresh [Patient intake](http://localhost:5173/patient), choose Hindi, Kannada, or Tamil, consent, and tap the microphone. Allow access, speak, and tap again to send the recording. Use fictional symptoms during testing. The [Doctor queue](http://localhost:5173/doctor) shows Whisper's English rendering in the draft when available, and the transcript toggle shows the original. **Type instead** is available when the microphone is blocked.

The intake asks only for missing information it recognizes, currently duration and pain severity. Patients can skip a question or review early. A correction is saved alongside the original statement and marked in the doctor’s draft. Under **Listen**, prompts, the read-back, emergency messages, and translated doctor replies can be spoken locally. The app detects eSpeak NG under `models/espeak-ng` or on PATH, with an optional `ESPEAK_NG_PATH` override. When eSpeak is unavailable, the browser can play a matching installed local voice.

Rule-based emergency detection is limited to explicit supported phrases and needs clinician and native-speaker validation. A match interrupts intake and adds an audit entry for the doctor. The live screen offers [112, India’s emergency response number](https://www.mha.gov.in/emergency-response-support-system-erss/).

Inference uses [faster-whisper](https://github.com/SYSTRAN/faster-whisper) on this computer, reads the model from `models/whisper-small`, and saves only the resulting text and draft. The first voice request loads the model. For mixed-language tests, set `STT_FORCE_LANGUAGE=false` before starting the backend to compare automatic detection with the default primary-language hint. Use Edge or Chrome at `localhost` for microphone access and check Windows microphone permissions if the browser cannot record. The health endpoint reports `voice_available` when the package and model files are present.

## Doctor replies

Install [Ollama for Windows](https://ollama.com/download/windows), open a fresh VS Code PowerShell terminal, and run `ollama pull gemma3:4b` once. Ollama serves text translation locally on port 11434. You can set `TRANSLATION_MODEL` to a different locally installed model.

If this workspace has the portable Ollama build in `models/ollama-runtime`, start it from a third VS Code terminal when the local Ollama service is stopped. The downloaded model is stored under `models/ollama`.

```powershell
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_MODELS = Join-Path (Get-Location) 'models\ollama'
.\models\ollama-runtime\ollama.exe serve
```

In the doctor view, enter an English message and choose **Preview translation**. Review and edit the patient-language text, or enter it yourself if the model is unavailable. Select **Send to patient** to deliver the reviewed text to the patient’s intake tab. The same tab can be refreshed while waiting for a reply.

Installation requires package access once. The scripted text flow uses local resources after installation and requires neither Ollama nor Whisper weights. Session records go into `data/triage.db` and expire after 60 minutes by default. Bind both servers to loopback and use fictional data.

For backend tests use `.\.venv\Scripts\python.exe -m pytest -q`. For a frontend build use `npm.cmd --prefix frontend run build`.

On Windows, `Permission denied` when recreating `.venv\Scripts\python.exe` can indicate that a running debugger, test, or Uvicorn server is using the executable. Stop that process before recreating the environment. If you switched Python versions or the environment contains packages from another version, rename `.venv` to an unused backup name such as `.venv-backup-old`, then create a fresh environment and install the requirements.

See [implementation status](IMPLEMENTATION_STATUS.md) for milestone scope and outstanding checks.
