from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class STTResult:
    text: str
    language: str | None = None
    duration: float | None = None
    uncertain: bool = False
    text_en: str | None = None


@dataclass(frozen=True)
class TTSResult:
    audio: bytes | None = None
    mime: str | None = None
    use_browser_tts: bool = False


class STTProvider(Protocol):
    async def transcribe(self, audio_bytes: bytes, mime: str, lang_hint: str) -> STTResult: ...


class LLMProvider(Protocol):
    async def complete_json(
        self, system: str, messages: list[dict], schema: dict, max_tokens: int
    ) -> dict: ...


class TTSProvider(Protocol):
    async def synthesize(self, text: str, lang: str) -> TTSResult: ...
