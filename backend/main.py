import asyncio
import base64
import logging
import sqlite3
import subprocess
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from time import perf_counter
from typing import Annotated, Literal
from uuid import UUID

import httpx
from anyio import CancelScope
from fastapi import FastAPI, HTTPException, Response, WebSocket, WebSocketDisconnect
from pydantic import Field, TypeAdapter, ValidationError

from . import config
from .db import SessionStore
from .intake import COPY, apply_red_flags, current_responses, next_question, scan
from .models import AudioInput, ClientMetric, DoctorReply, End, Extraction, PatientAction, ReplyDraft, ReplyInput, Review, Session, SoapNote, Start, TextInput, Turn, TurnMetrics
from .providers.base import STTProvider
from .providers.local_tts import find_espeak, synthesize
from .providers.local_whisper import LocalWhisperSTT, decode_pcm
from .providers.mock import MockLLM, MockSTT, load_scenarios
from .providers.translation import translate

logger = logging.getLogger(__name__)
payload = TypeAdapter(Annotated[Start | AudioInput | TextInput | ClientMetric | End | PatientAction, Field(discriminator="type")])


def now() -> datetime:
    return datetime.now(timezone.utc)


def elapsed(started: float) -> int:
    return round((perf_counter() - started) * 1000)


def create_app(demo: bool = config.DEMO_MODE, store: SessionStore | None = None,
               stt: STTProvider | None = None) -> FastAPI:
    store = store or SessionStore(config.DB_PATH, config.SESSION_TTL_MIN)
    scenarios = load_scenarios(config.ROOT / "demo" / "scenarios.json")
    llm = MockLLM(scenarios)
    local_stt = LocalWhisperSTT(config.STT_MODEL_PATH, config.STT_DEVICE,
                                config.STT_COMPUTE_TYPE, config.STT_FORCE_LANGUAGE,
                                skip_translation=lambda text: bool(scan(text)))
    offline_voice = find_espeak(config.ROOT)
    speech_slots = asyncio.Semaphore(2)
    subscribers: set[asyncio.Queue[dict]] = set()

    def voice_available() -> bool:
        return not demo and (stt is not None or local_stt.available)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await asyncio.to_thread(store.initialize)

        async def expire_sessions() -> None:
            while True:
                await asyncio.to_thread(store.expire)
                await asyncio.sleep(30)

        await asyncio.to_thread(store.expire)
        expiry = asyncio.create_task(expire_sessions())
        try:
            yield
        finally:
            expiry.cancel()
            await asyncio.gather(expiry, return_exceptions=True)

    app = FastAPI(title=config.PROJECT_NAME, lifespan=lifespan)

    def publish(event: str, session_id: str) -> None:
        for queue in subscribers:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait({"type": event, "id": session_id})

    @app.get("/api/health")
    def health() -> dict:
        voice = voice_available()
        return {"ok": True, "project_name": config.PROJECT_NAME, "demo_mode": demo,
                "primary_lang": config.PRIMARY_LANG,
                "patient_languages": [config.PRIMARY_LANG] if demo else list(config.PATIENT_LANGUAGES),
                "voice_available": voice,
                "offline_playback": bool(offline_voice),
                "provider_status": {
                    "stt": "mock" if demo else ("local_whisper" if voice else "unavailable"),
                    "llm": "mock" if demo else "unavailable",
                    "tts": "espeak_ng" if offline_voice else "browser_local",
                },
                "scenarios": {key: {"text": value.text} for key, value in scenarios.items()} if demo else {}}

    @app.get("/api/sessions")
    def sessions() -> list[Session]:
        return store.list()

    @app.get("/api/sessions/{session_id}")
    def get_session(session_id: UUID) -> Session:
        session = store.get(str(session_id))
        if session is None:
            raise HTTPException(404, "Session not found")
        return session

    @app.post("/api/sessions/{session_id}/review")
    async def review_session(session_id: UUID, review: Review) -> Session:
        try:
            session = await asyncio.to_thread(store.review, str(session_id), review)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        if session is None:
            raise HTTPException(404, "Session not found")
        publish("session_updated", session.id)
        return session

    @app.delete("/api/sessions/{session_id}", status_code=204)
    async def delete_session(session_id: UUID) -> None:
        if not await asyncio.to_thread(store.delete, str(session_id)):
            raise HTTPException(404, "Session not found")
        publish("session_deleted", str(session_id))

    @app.post("/api/sessions/{session_id}/reply/preview")
    async def preview_reply(session_id: UUID, request: ReplyInput) -> ReplyDraft:
        session = await asyncio.to_thread(get_session, session_id)
        if session.state != "DONE":
            raise HTTPException(409, "Wait until the patient submits their intake.")
        text = request.text.strip()
        if not text:
            raise HTTPException(422, "Enter an English message first.")
        try:
            localized = await translate(text, "English", config.PATIENT_LANGUAGES[session.lang],
                                        config.TRANSLATION_MODEL)
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            logger.warning("Reply translation failed (%s)", type(exc).__name__)
            raise HTTPException(503, "Local translation is unavailable. Start Ollama with the translation model, or enter the patient-language text yourself.") from exc
        return ReplyDraft(text=text, text_local=localized)

    @app.post("/api/sessions/{session_id}/reply")
    async def send_reply(session_id: UUID, request: ReplyDraft) -> DoctorReply:
        session = await asyncio.to_thread(get_session, session_id)
        if session.state != "DONE":
            raise HTTPException(409, "Wait until the patient submits their intake.")
        text, localized = request.text.strip(), request.text_local.strip()
        if not text or not localized:
            raise HTTPException(422, "Both message fields are required.")
        reply = DoctorReply(text=text, text_local=localized, sent_at=now())
        if not await asyncio.to_thread(store.send_reply, session.id, reply):
            raise HTTPException(404, "Session not found")
        publish("session_updated", session.id)
        return reply

    @app.get("/api/patient/{session_id}/reply")
    def patient_reply(session_id: UUID) -> dict:
        session = get_session(session_id)
        reply = session.doctor_reply
        return {"lang": session.lang, "text": reply.text_local if reply else None,
                "emergency": session.emergency_message,
                "transcript": [turn.text for turn in current_responses(session)]}

    @app.get("/api/patient/{session_id}/speech/{source}")
    async def patient_speech(session_id: UUID, source: Literal["prompt", "reply", "emergency"]) -> Response:
        if not offline_voice:
            raise HTTPException(503, "Server speech playback is unavailable.")
        session = await asyncio.to_thread(get_session, session_id)
        if source == "reply":
            text = session.doctor_reply.text_local if session.doctor_reply else None
        elif source == "emergency":
            text = session.emergency_message
        else:
            prompt = next((turn.text for turn in reversed(session.turns) if turn.role == "assistant"), None)
            text = prompt or COPY[session.lang]["complaint"]
            if session.state == "CONFIRM":
                text = ". ".join([*(turn.text for turn in current_responses(session)), text])
        if not text:
            raise HTTPException(404, "No message is available to read.")
        try:
            async with speech_slots:
                wav = await asyncio.to_thread(synthesize, offline_voice, text, session.lang)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            logger.warning("Local speech synthesis failed (%s)", type(exc).__name__)
            raise HTTPException(503, "Speech playback failed.") from exc
        return Response(wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})

    def build_note(session: Session) -> SoapNote:
        labels = {"complaint": "Initial report", "duration": "Duration response",
                  "severity": "Severity response", "correction": "Patient correction"}
        responses = current_responses(session)
        subjective = "\n".join(
            f"{labels[turn.kind]}: {turn.text_en or turn.text}"
            if turn.kind and len(responses) > 1 else turn.text_en or turn.text
            for turn in responses
        )
        uncertainty = list(session.extraction.uncertainty_notes)
        if any(turn.kind == "correction" for turn in responses):
            uncertainty.append("Review the patient correction alongside the original statement.")
        if any(turn.text_en is None for turn in responses):
            uncertainty.append("Some responses are shown in the original language.")
        return SoapNote(
            subjective=subjective, objective="No vitals or examination available.",
            assessment="Emergency escalation triggered. Clinician review pending." if session.red_flags
                       else "Triage assessment is pending clinician review.",
            plan="Suggested clinician follow-up: verify the reported symptoms.",
            urgency=session.final_urgency,
            red_flag_summary=[flag.rule_id for flag in session.red_flags],
            uncertainty_flags=uncertainty, generated_at=now(),
        )

    async def accept_local(socket: WebSocket) -> bool:
        origin = socket.headers.get("origin")
        if origin and origin not in {
            f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 4173, 8000)
        }:
            await socket.close(code=1008)
            return False
        await socket.accept()
        return True

    @app.websocket("/ws/doctor")
    async def doctor(socket: WebSocket) -> None:
        if not await accept_local(socket):
            return
        queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=16)
        subscribers.add(queue)
        disconnected = asyncio.create_task(socket.receive())
        pending = None
        try:
            await socket.send_json({"type": "connected"})
            while True:
                pending = asyncio.create_task(queue.get())
                done, _ = await asyncio.wait((disconnected, pending), return_when=asyncio.FIRST_COMPLETED)
                if disconnected in done:
                    break
                await socket.send_json(pending.result())
        except (WebSocketDisconnect, OSError):
            pass
        finally:
            subscribers.discard(queue)
            tasks = [task for task in (disconnected, pending) if task is not None]
            for task in tasks:
                task.cancel()
            with CancelScope(shield=True):
                await asyncio.gather(*tasks, return_exceptions=True)

    @app.websocket("/ws/patient/{session_id}")
    async def patient(socket: WebSocket, session_id: UUID) -> None:
        if not await accept_local(socket):
            return
        session = None
        scenario = None

        async def error(code: str, fallback: str | None = None) -> None:
            await socket.send_json({"type": "error", "code": code, "fallback": fallback})

        async def advance(active: Session, prompt: str, *, turn: Turn | None = None,
                          metric: TurnMetrics | None = None, read_back: bool = False,
                          emergency: bool = False) -> bool:
            responses = [item.text for item in current_responses(active)] if read_back else []
            if prompt:
                active.turns.append(Turn(role="assistant", text=prompt, ts=now()))
            if metric:
                active.metrics.append(metric)
            if not await asyncio.to_thread(store.save, active):
                await error("SESSION_REMOVED")
                return False
            publish("emergency_alert" if emergency else "note_ready" if active.state == "DONE" else "session_updated",
                    active.id)
            if emergency:
                await socket.send_json({"type": "emergency", "text": prompt})
            if turn:
                await socket.send_json({"type": "transcript", **turn.model_dump(mode="json")})
            if prompt and not emergency:
                await socket.send_json({"type": "assistant", "text": prompt, "read_back": responses,
                                        "use_browser_tts": True})
            if metric:
                await socket.send_json({"type": "metrics", **metric.model_dump()})
            await socket.send_json({"type": "state", "state": active.state, "question": active.pending_question})
            if active.state == "DONE":
                await socket.send_json({"type": "done"})
            return True

        def choose_next(active: Session) -> tuple[str, bool]:
            question = next_question(active, config.MAX_FOLLOWUPS)
            active.pending_question = question
            if question:
                active.asked_questions.append(question)
                active.state = "FOLLOWUP_LOOP"
                return COPY[active.lang][question], False
            active.state = "CONFIRM"
            return COPY[active.lang]["read_back"], True

        try:
            while True:
                try:
                    message = payload.validate_json(await socket.receive_text())
                except ValidationError:
                    await error("INVALID_MESSAGE")
                    continue

                if isinstance(message, Start):
                    if session is not None:
                        await error("ALREADY_STARTED")
                        continue
                    if message.lang not in config.PATIENT_LANGUAGES or (demo and message.lang != config.PRIMARY_LANG):
                        await error("UNSUPPORTED_LANGUAGE")
                        continue
                    if demo and message.scenario not in scenarios:
                        await error("UNKNOWN_SCENARIO")
                        continue
                    scenario = scenarios[message.scenario] if demo else None
                    candidate = Session(id=str(session_id), created_at=now(), lang=message.lang,
                                        state="CHIEF_COMPLAINT")
                    try:
                        await asyncio.to_thread(store.create, candidate)
                    except sqlite3.IntegrityError:
                        await error("SESSION_EXISTS")
                        continue
                    session = candidate
                    publish("session_created", session.id)
                    await socket.send_json({"type": "state", "state": session.state})
                    continue
                if session is None:
                    await error("CONSENT_REQUIRED")
                    continue
                if isinstance(message, End):
                    await socket.close()
                    return
                if isinstance(message, ClientMetric):
                    # Client timing is part of the protocol. This scaffold does not record playback metrics.
                    continue
                if session.state == "DONE":
                    await error("SESSION_COMPLETE")
                    continue

                localized = COPY[session.lang]
                if isinstance(message, PatientAction):
                    if message.type == "confirm" and session.state == "CONFIRM":
                        session.state = "DONE"
                        session.soap = build_note(session)
                        saved = await advance(session, localized["saved"])
                    elif message.type == "correct" and session.state == "CONFIRM":
                        session.state = "CORRECTION"
                        saved = await advance(session, localized["correction"])
                    elif message.type == "skip" and session.state == "FOLLOWUP_LOOP":
                        prompt, read_back = choose_next(session)
                        saved = await advance(session, prompt, read_back=read_back)
                    elif message.type == "read_back" and session.state in {"FOLLOWUP_LOOP", "CORRECTION"}:
                        session.state = "CONFIRM"
                        session.pending_question = None
                        saved = await advance(session, localized["read_back"], read_back=True)
                    else:
                        await error("INVALID_ACTION")
                        continue
                    if not saved:
                        return
                    continue
                if session.state == "CONFIRM":
                    await error("CONFIRM_OR_CORRECT")
                    continue
                if len(current_responses(session)) >= 12:
                    session.state = "CONFIRM"
                    if not await advance(session, localized["read_back"], read_back=True):
                        return
                    continue

                started = perf_counter()
                stt_ms = 0
                text_en = None
                if isinstance(message, AudioInput):
                    if not demo and not voice_available():
                        await error("STT_UNAVAILABLE", "text")
                        continue
                    audio = b""
                    try:
                        audio = base64.b64decode(message.data_b64, validate=True)
                        provider = MockSTT(scenario) if scenario else (stt or local_stt)
                        if provider is not local_stt:
                            decode_pcm(audio)
                        result = await provider.transcribe(audio, message.mime, session.lang)
                    except Exception as exc:
                        logger.warning("Voice transcription failed (%s)", type(exc).__name__)
                        await error("STT_FAIL", "text")
                        continue
                    finally:
                        del audio, message
                    text = result.text.strip()
                    text_en = result.text_en
                    if result.uncertain or not text:
                        await error("NO_SPEECH", "text")
                        continue
                    stt_ms = elapsed(started)
                else:
                    text = message.text.strip()
                    if not text:
                        await error("EMPTY_TEXT", "text")
                        continue
                if scenario and text.casefold() == scenario.text.casefold():
                    text_en = scenario.text_en
                kind = "correction" if session.state == "CORRECTION" else session.pending_question or "complaint"
                turn = Turn(role="patient", text=text, ts=now(), text_en=text_en, kind=kind)
                session.turns.append(turn)

                step = perf_counter()
                emergency = apply_red_flags(session)
                redflag_ms = elapsed(step)
                step = perf_counter()
                if demo and kind == "complaint" and not emergency:
                    extraction = await llm.complete_json("", [{"content": text, "turn": len(session.turns)}],
                                                         Extraction.model_json_schema(), 512)
                    session.extraction = Extraction.model_validate(extraction)
                elif not session.extraction.uncertainty_notes:
                    session.extraction = Extraction(uncertainty_notes=[
                        "Verify the transcript with the patient. Clinical assessment is pending."
                    ])
                llm_ms = elapsed(step)
                if emergency:
                    prompt = localized["demo_emergency" if demo else "emergency"]
                    session.emergency_message = prompt
                    session.pending_question = None
                    session.state = "DONE"
                    session.soap = build_note(session)
                    read_back = False
                else:
                    prompt, read_back = choose_next(session)
                metric = TurnMetrics(turn=len(session.metrics) + 1, stt_ms=stt_ms,
                                     redflag_ms=redflag_ms, llm_ms=llm_ms,
                                     server_total_ms=elapsed(started))
                if not await advance(session, prompt, turn=turn, metric=metric,
                                     read_back=read_back, emergency=emergency):
                    return
        except WebSocketDisconnect:
            pass

    return app


app = create_app()
