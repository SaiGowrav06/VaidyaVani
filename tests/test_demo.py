import base64
import io
import wave
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend import config
from backend.db import SessionStore
from backend.main import create_app
from backend.providers.base import STTResult
from backend.intake import scan


def messages_to_state(socket):
    events = []
    while True:
        message = socket.receive_json()
        events.append(message)
        assert message["type"] != "error", message
        if message["type"] == "state":
            return events


def confirm_intake(socket):
    socket.send_json({"type": "confirm"})
    events = messages_to_state(socket)
    assert events[-1]["state"] == "DONE"
    assert socket.receive_json()["type"] == "done"


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(demo=True, store=SessionStore(tmp_path / "test.db", 60))) as client:
        yield client


@pytest.mark.parametrize("scenario", ["routine", "chest", "obstetric"])
def test_demo_intake_review_and_delete(client, scenario):
    health = client.get("/api/health").json()
    assert health["ok"] is True
    assert health["provider_status"]["stt"] == "mock"
    assert health["provider_status"]["tts"] in {"espeak_ng", "browser_local"}

    session_id = str(uuid4())
    path = f"/api/sessions/{session_id}"
    text = health["scenarios"][scenario]["text"]
    with client.websocket_connect("/ws/doctor") as doctor, client.websocket_connect(f"/ws/patient/{session_id}") as patient:
        assert doctor.receive_json()["type"] == "connected"
        patient.send_json({"type": "text", "text": text})
        assert patient.receive_json()["code"] == "CONSENT_REQUIRED"

        patient.send_json({"type": "start", "lang": config.PRIMARY_LANG, "scenario": scenario})
        assert patient.receive_json()["state"] == "CHIEF_COMPLAINT"
        assert doctor.receive_json()["type"] == "session_created"
        assert client.post(path + "/review", json={"confirmed": True}).status_code == 409

        patient.send_json({"type": "audio", "mime": "audio/wav", "data_b64": "not base64"})
        assert patient.receive_json() == {"type": "error", "code": "STT_FAIL", "fallback": "text"}
        patient.send_json({"type": "text", "text": text})
        events = messages_to_state(patient)
        assert next(event for event in events if event["type"] == "transcript")["text"] == text
        if scenario == "routine":
            assert events[-1]["question"] == "duration"
            assert doctor.receive_json()["type"] == "session_updated"
            patient.send_json({"type": "skip"})
            assert messages_to_state(patient)[-1]["state"] == "CONFIRM"
            assert doctor.receive_json()["type"] == "session_updated"
            confirm_intake(patient)
            assert doctor.receive_json()["type"] == "note_ready"
        else:
            assert events[0]["type"] == "emergency"
            assert events[-1]["state"] == "DONE"
            assert patient.receive_json()["type"] == "done"
            assert doctor.receive_json()["type"] == "emergency_alert"

        session = client.get(path).json()
        assert session["reviewed"] is False
        assert session["soap"]["subjective"] == session["turns"][0]["text_en"]
        assert session["final_urgency"] == ("ROUTINE" if scenario == "routine" else "EMERGENCY")
        for symptom in session["extraction"]["symptoms"]:
            assert symptom["evidence"]
            for evidence in symptom["evidence"]:
                assert evidence["quote"] in session["turns"][evidence["turn"] - 1]["text"]

        review = client.post(path + "/review", json={"confirmed": True, "edits": {"plan": "Verify symptoms."}})
        assert review.status_code == 200
        assert review.json()["reviewed"] is True
        assert review.json()["doctor_edits"]["plan"] == "Verify symptoms."
        assert client.delete(path).status_code == 204
        assert client.get(path).status_code == 404


def encoded_wav() -> str:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\0\0" * 1600)
    return base64.b64encode(buffer.getvalue()).decode()


def test_mock_wav_is_not_in_session(client):
    encoded = encoded_wav()
    session_id = str(uuid4())
    with client.websocket_connect(f"/ws/patient/{session_id}") as patient:
        patient.send_json({"type": "start", "lang": config.PRIMARY_LANG})
        patient.receive_json()
        patient.send_json({"type": "audio", "mime": "audio/wav", "data_b64": encoded})
        events = messages_to_state(patient)
        assert events[0]["type"] == "transcript"
        assert events[-1]["state"] == "FOLLOWUP_LOOP"
        patient.send_json({"type": "read_back"})
        assert messages_to_state(patient)[-1]["state"] == "CONFIRM"
        confirm_intake(patient)
    assert encoded not in client.get(f"/api/sessions/{session_id}").text


def test_manual_intake_appears_for_doctor_without_voice_model(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STT_MODEL_PATH", tmp_path / "missing")
    app = create_app(demo=False, store=SessionStore(tmp_path / "test.db", 60))
    text = "Kal se gala kharab hai."
    session_id = str(uuid4())
    with TestClient(app) as client:
        health = client.get("/api/health").json()
        assert health["ok"] is True
        assert health["voice_available"] is False
        assert client.get("/api/sessions").json() == []

        with client.websocket_connect(f"/ws/patient/{session_id}") as patient:
            patient.send_json({"type": "start", "lang": config.PRIMARY_LANG})
            patient.receive_json()
            patient.send_json({"type": "audio", "mime": "audio/wav", "data_b64": encoded_wav()})
            assert patient.receive_json()["code"] == "STT_UNAVAILABLE"
            patient.send_json({"type": "text", "text": text})
            events = messages_to_state(patient)
            assert events[0]["text"] == text
            assert events[-1]["state"] == "CONFIRM"
            confirm_intake(patient)
            assert client.get("/api/sessions").json()[0]["soap"]["subjective"] == text


def test_live_voice_transcript_and_doctor_reply(tmp_path, monkeypatch):
    text = "ನನಗೆ ನಿನ್ನೆಯಿಂದ ಕೆಮ್ಮು ಇದೆ."
    english = "I have had a cough since yesterday."
    localized = "ನಿಮ್ಮ ಲಕ್ಷಣಗಳನ್ನು ಪರಿಶೀಲಿಸಿದ್ದೇನೆ."

    async def stub_translate(text: str, source: str, target: str, model: str) -> str:
        assert source == "English"
        assert target == "Kannada"
        return localized

    monkeypatch.setattr("backend.main.translate", stub_translate)

    class StubSTT:
        calls = 0

        async def transcribe(self, audio_bytes: bytes, mime: str, lang_hint: str) -> STTResult:
            assert audio_bytes.startswith(b"RIFF")
            assert mime == "audio/wav"
            assert lang_hint == "kanglish"
            self.calls += 1
            if self.calls == 1:
                return STTResult("", uncertain=True)
            return STTResult(text, text_en=english)

    app = create_app(demo=False, store=SessionStore(tmp_path / "test.db", 60), stt=StubSTT())
    session_id = str(uuid4())
    with TestClient(app) as client, client.websocket_connect("/ws/doctor") as doctor:
        assert client.get("/api/health").json()["voice_available"] is True
        assert client.get("/api/health").json()["patient_languages"] == ["hinglish", "kanglish", "tanglish"]
        assert doctor.receive_json()["type"] == "connected"
        with client.websocket_connect(f"/ws/patient/{session_id}") as patient:
            patient.send_json({"type": "start", "lang": "kanglish"})
            patient.receive_json()
            assert doctor.receive_json()["type"] == "session_created"
            recording = {"type": "audio", "mime": "audio/wav", "data_b64": encoded_wav()}
            patient.send_json(recording)
            assert patient.receive_json()["code"] == "NO_SPEECH"
            assert client.get("/api/sessions").json()[0]["turns"] == []
            patient.send_json(recording)
            assert messages_to_state(patient)[0]["text"] == text
            assert doctor.receive_json()["type"] == "session_updated"
            confirm_intake(patient)
            assert doctor.receive_json() == {"type": "note_ready", "id": session_id}
            session = client.get("/api/sessions").json()[0]
            assert session["turns"][0]["text"] == text
            assert session["turns"][0]["text_en"] == english
            assert session["soap"]["subjective"] == english
            assert session["extraction"]["symptoms"] == []
            route = f"/api/sessions/{session_id}/reply"
            patient_route = f"/api/patient/{session_id}/reply"
            preview = client.post(route + "/preview", json={"text": "I reviewed your symptoms."})
            assert preview.status_code == 200
            assert preview.json()["text_local"] == localized
            assert client.get(patient_route).json()["text"] is None
            assert client.post(route, json=preview.json()).status_code == 200
            assert doctor.receive_json()["type"] == "session_updated"
            result = client.get(patient_route).json()
            assert result["lang"] == "kanglish"
            assert result["text"] == localized
            assert result["transcript"] == [text]


def test_adaptive_questions_and_correction_are_preserved(client):
    session_id = str(uuid4())
    with client.websocket_connect(f"/ws/patient/{session_id}") as patient:
        patient.send_json({"type": "start", "lang": config.PRIMARY_LANG})
        patient.receive_json()
        patient.send_json({"type": "text", "text": "Pet mein dard hai."})
        assert messages_to_state(patient)[-1]["question"] == "duration"
        patient.send_json({"type": "text", "text": "Kal se."})
        assert messages_to_state(patient)[-1]["question"] == "severity"
        patient.send_json({"type": "text", "text": "4 out of 10."})
        events = messages_to_state(patient)
        assert events[-1]["state"] == "CONFIRM"
        assert events[1]["read_back"] == ["Pet mein dard hai.", "Kal se.", "4 out of 10."]
        patient.send_json({"type": "correct"})
        assert messages_to_state(patient)[-1]["state"] == "CORRECTION"
        patient.send_json({"type": "text", "text": "Actually, it started today."})
        assert messages_to_state(patient)[-1]["state"] == "CONFIRM"
        confirm_intake(patient)
    session = client.get(f"/api/sessions/{session_id}").json()
    assert session["asked_questions"] == ["duration", "severity"]
    assert "Duration response: Kal se." in session["soap"]["subjective"]
    assert "Patient correction: Actually, it started today." in session["soap"]["subjective"]


@pytest.mark.parametrize("text", [
    "I don't have chest pain, but I am sweating.",
    "Seene mein dard nahi hai aur paseena aa raha hai.",
    "I am pregnant, but no bleeding.",
])
def test_negated_red_flags_do_not_escalate(text):
    assert scan(text) == []


@pytest.mark.parametrize("text", ["ಸಹಾಯ ಮಾಡಿ, ಉಸಿರಾಡಲು ಆಗುತ್ತಿಲ್ಲ.", "மூச்சு விட முடியவில்லை."])
def test_native_script_emergency_rules(text):
    assert scan(text)[0].rule_id == "RESP-01"


def test_emergency_during_correction_interrupts_confirmation(client):
    session_id = str(uuid4())
    with client.websocket_connect(f"/ws/patient/{session_id}") as patient:
        patient.send_json({"type": "start", "lang": config.PRIMARY_LANG})
        patient.receive_json()
        patient.send_json({"type": "text", "text": "I have had a cough since yesterday."})
        assert messages_to_state(patient)[-1]["state"] == "CONFIRM"
        patient.send_json({"type": "correct"})
        messages_to_state(patient)
        patient.send_json({"type": "text", "text": "I cannot breathe."})
        events = messages_to_state(patient)
        assert events[0]["type"] == "emergency"
        assert "112" in events[0]["text"]
        assert events[-1]["state"] == "DONE"
    session = client.get(f"/api/sessions/{session_id}").json()
    assert session["final_urgency"] == "EMERGENCY"
    assert "Patient correction: I cannot breathe." in session["soap"]["subjective"]
