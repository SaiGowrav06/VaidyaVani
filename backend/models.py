from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Urgency = Literal["ROUTINE", "URGENT", "EMERGENCY"]


class Evidence(BaseModel):
    quote: str
    turn: int


class Symptom(BaseModel):
    name: str
    verbatim_term: str | None = None
    duration: str | None = None
    onset: str | None = None
    severity: int | None = Field(default=None, ge=1, le=10)
    site: str | None = None
    character: str | None = None
    evidence: list[Evidence] = Field(default_factory=list)


class History(BaseModel):
    conditions: list[str] = Field(default_factory=list)
    medications: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    pregnancy: Literal["yes", "no", "unknown", "not_applicable"] = "unknown"


class Demographics(BaseModel):
    age_years: float | None = None
    sex: Literal["male", "female", "other"] | None = None
    is_infant: bool = False
    is_child_under5: bool = False


class Extraction(BaseModel):
    chief_complaint: str | None = None
    symptoms: list[Symptom] = Field(default_factory=list)
    associated: list[str] = Field(default_factory=list)
    negatives: list[str] = Field(default_factory=list)
    history: History = Field(default_factory=History)
    demographics: Demographics = Field(default_factory=Demographics)
    missing_fields: list[str] = Field(default_factory=list)
    uncertainty_notes: list[str] = Field(default_factory=list)
    llm_urgency: Urgency = "ROUTINE"


class RedFlagHit(BaseModel):
    rule_id: str
    category: str
    urgency: Literal["URGENT", "EMERGENCY"]
    matched_terms: list[str]
    matched_in: Literal["transcript", "extraction"]
    rationale: str


class SoapNote(BaseModel):
    subjective: str
    objective: str
    assessment: str
    plan: str
    urgency: Urgency
    red_flag_summary: list[str]
    uncertainty_flags: list[str]
    generated_at: datetime


class TurnMetrics(BaseModel):
    turn: int
    vad_end_to_send_ms: int | None = None
    stt_ms: int = 0
    redflag_ms: int = 0
    llm_ms: int = 0
    tts_ms: int = 0
    server_total_ms: int = 0
    perceived_ms: int | None = None


class Turn(BaseModel):
    role: Literal["patient", "assistant"]
    text: str
    text_en: str | None = None
    ts: datetime
    kind: Literal["complaint", "duration", "severity", "correction"] | None = None


class ReplyInput(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class ReplyDraft(ReplyInput):
    text_local: str = Field(min_length=1, max_length=4000)


class DoctorReply(ReplyDraft):
    sent_at: datetime


class Session(BaseModel):
    id: str
    created_at: datetime
    lang: str
    state: str
    turns: list[Turn] = Field(default_factory=list)
    extraction: Extraction = Field(default_factory=Extraction)
    red_flags: list[RedFlagHit] = Field(default_factory=list)
    final_urgency: Urgency = "ROUTINE"
    soap: SoapNote | None = None
    metrics: list[TurnMetrics] = Field(default_factory=list)
    reviewed: bool = False
    doctor_edits: dict[str, str] | None = None
    doctor_reply: DoctorReply | None = None
    pending_question: Literal["duration", "severity"] | None = None
    asked_questions: list[Literal["duration", "severity"]] = Field(default_factory=list)
    emergency_message: str | None = None


class Start(BaseModel):
    type: Literal["start"]
    lang: str
    scenario: str = "routine"


class TextInput(BaseModel):
    type: Literal["text"]
    text: str = Field(min_length=1, max_length=4000)


class AudioInput(BaseModel):
    type: Literal["audio"]
    mime: Literal["audio/wav"]
    data_b64: str = Field(min_length=1, max_length=1_800_000)
    t_speech_end: int | None = None


class ClientMetric(BaseModel):
    type: Literal["client_metric"]
    turn: int = Field(ge=1)
    perceived_ms: int = Field(ge=0, le=300_000)


class End(BaseModel):
    type: Literal["end"]


class PatientAction(BaseModel):
    type: Literal["confirm", "correct", "skip", "read_back"]


class Review(BaseModel):
    confirmed: bool
    edits: dict[Literal["subjective", "objective", "assessment", "plan"], str] = Field(default_factory=dict)
