import json
from dataclasses import dataclass
from pathlib import Path

from .base import STTResult, TTSResult
from ..models import Evidence, Extraction, Symptom


@dataclass(frozen=True)
class Scenario:
    text: str
    text_en: str
    symptoms: dict[str, str]


def load_scenarios(path: Path) -> dict[str, Scenario]:
    return {key: Scenario(**value) for key, value in json.loads(path.read_text(encoding="utf-8")).items()}


class MockSTT:
    def __init__(self, scenario: Scenario):
        self.scenario = scenario

    async def transcribe(self, audio_bytes: bytes, mime: str, lang_hint: str) -> STTResult:
        return STTResult(self.scenario.text)


class MockLLM:
    def __init__(self, scenarios: dict[str, Scenario]):
        self.scenarios = {scenario.text.casefold(): scenario for scenario in scenarios.values()}

    async def complete_json(
        self, system: str, messages: list[dict], schema: dict, max_tokens: int
    ) -> dict:
        message = messages[-1]
        text = message["content"]
        scenario = self.scenarios.get(text.casefold())
        symptoms = []
        if scenario:
            for name, term in scenario.symptoms.items():
                start = text.casefold().index(term.casefold())
                quote = text[start:start + len(term)]
                symptoms.append(Symptom(name=name, verbatim_term=quote,
                                        evidence=[Evidence(quote=quote, turn=message["turn"])]))
        extraction = Extraction(
            chief_complaint=symptoms[0].name if symptoms else None,
            symptoms=symptoms,
            uncertainty_notes=["Synthetic intake; urgency has not been assessed."]
            if symptoms else ["No scripted extraction matched this transcript."],
        )
        return extraction.model_dump()


class MockTTS:
    async def synthesize(self, text: str, lang: str) -> TTSResult:
        return TTSResult(use_browser_tts=True)
