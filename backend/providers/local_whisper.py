import asyncio
import io
import logging
import wave
from collections.abc import Callable
from importlib.util import find_spec
from pathlib import Path

from .base import STTResult

SAMPLE_RATE = 16_000
MAX_SECONDS = 30
LANGUAGE_HINTS = {"hinglish": "hi", "kanglish": "kn", "tanglish": "ta"}
MODEL_FILES = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")
logger = logging.getLogger(__name__)


def decode_pcm(audio: bytes) -> bytes:
    try:
        with wave.open(io.BytesIO(audio), "rb") as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, SAMPLE_RATE):
                raise ValueError("Expected mono 16 kHz PCM WAV")
            frames = wav.getnframes()
            if not 1 <= frames <= SAMPLE_RATE * MAX_SECONDS:
                raise ValueError("Recording length is out of bounds")
            pcm = wav.readframes(frames)
            if len(pcm) != frames * 2:
                raise ValueError("Incomplete WAV recording")
            return pcm
    except (wave.Error, EOFError) as exc:
        raise ValueError("Invalid WAV recording") from exc


class LocalWhisperSTT:
    def __init__(self, path: Path, device: str, compute_type: str, force_language: bool,
                 skip_translation: Callable[[str], bool] | None = None):
        self.path = path
        self.device = device
        self.compute_type = compute_type
        self.force_language = force_language
        self.skip_translation = skip_translation
        self._lock = asyncio.Lock()
        self._model = None

    @property
    def available(self) -> bool:
        return find_spec("faster_whisper") is not None and all(
            (self.path / name).is_file() for name in MODEL_FILES
        )

    async def transcribe(self, audio_bytes: bytes, mime: str, lang_hint: str) -> STTResult:
        if mime != "audio/wav":
            raise ValueError("Expected WAV audio")
        pcm = decode_pcm(audio_bytes)
        async with self._lock:
            return await asyncio.to_thread(self._transcribe, pcm, lang_hint)

    def _transcribe(self, pcm: bytes, lang_hint: str) -> STTResult:
        import numpy as np
        from faster_whisper import WhisperModel

        if self._model is None:
            if not self.available:
                raise RuntimeError("Local Whisper model is unavailable")
            self._model = WhisperModel(str(self.path), device=self.device,
                                       compute_type=self.compute_type, local_files_only=True)
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        language = LANGUAGE_HINTS.get(lang_hint) if self.force_language else None
        segments, info = self._model.transcribe(
            samples, language=language, task="transcribe", beam_size=1,
            vad_filter=True, condition_on_previous_text=False,
        )
        text = " ".join(segment.text.strip() for segment in segments if segment.text.strip())
        text_en = text if info.language == "en" else None
        if text and text_en is None and not (self.skip_translation and self.skip_translation(text)):
            try:
                translated, _ = self._model.transcribe(
                    samples, language=info.language, task="translate", beam_size=3,
                    vad_filter=True, condition_on_previous_text=False,
                )
                text_en = " ".join(segment.text.strip() for segment in translated if segment.text.strip()) or None
            except (RuntimeError, ValueError) as exc:
                logger.warning("Speech translation failed (%s)", type(exc).__name__)
        return STTResult(text=text, language=info.language, duration=info.duration, uncertain=not text, text_en=text_en)
