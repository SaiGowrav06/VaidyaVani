import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

PROJECT_NAME = "VaidyaVani"
DEMO_MODE = os.getenv("DEMO_MODE", "false").lower() == "true"
PRIMARY_LANG = os.getenv("PRIMARY_LANG", "hinglish")
DB_PATH = ROOT / "data" / "triage.db"
SESSION_TTL_MIN = int(os.getenv("SESSION_TTL_MIN", "60"))
STT_MODEL_PATH = (ROOT / os.getenv("STT_MODEL_PATH", "models/whisper-small")).resolve()
STT_DEVICE = os.getenv("STT_DEVICE", "cpu")
STT_COMPUTE_TYPE = os.getenv("STT_COMPUTE_TYPE", "int8")
STT_FORCE_LANGUAGE = os.getenv("STT_FORCE_LANGUAGE", "true").lower() == "true"
TRANSLATION_MODEL = os.getenv("TRANSLATION_MODEL", "gemma3:4b")
PATIENT_LANGUAGES = {"hinglish": "Hindi", "kanglish": "Kannada", "tanglish": "Tamil"}
MAX_FOLLOWUPS = max(0, min(5, int(os.getenv("MAX_FOLLOWUPS", "5"))))
