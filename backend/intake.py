import re
import unicodedata
from typing import Literal

from .models import RedFlagHit, Session, Turn

# Only explicit phrases count. The original assistant prompts are never scanned.
TERMS = {
    "chest": ("chest pain", "seene mein dard", "chest mein dard", "सीने में दर्द",
              "ಎದೆ ನೋವು", "ede novu", "நெஞ்சு வலி", "nenju vali"),
    "sweating": ("sweating", "paseena", "pasina", "पसीना", "ಬೆವರು", "bevuru", "வியர்வை", "viyarvai"),
    "breathing": ("cannot breathe", "can't breathe", "gasping for air", "saans nahi aa rahi",
                  "सांस नहीं आ रही", "साँस नहीं आ रही", "ಉಸಿರಾಡಲು ಆಗುತ್ತಿಲ್ಲ", "usiraadalu aguttilla",
                  "மூச்சு விட முடியவில்லை", "moochu vida mudiyala"),
    "stroke": ("face drooping", "slurred speech", "sudden one sided weakness", "अचानक चेहरा टेढ़ा",
               "ಮುಖ ಒಂದು ಕಡೆ ವಾಲಿದೆ", "முகம் ஒரு பக்கம் சாய்ந்துவிட்டது"),
    "pregnant": ("pregnant", "garbhavati", "गर्भवती", "ಗರ್ಭಿಣಿ", "கர்ப்பமாக"),
    "heavy_bleeding": ("heavy vaginal bleeding", "heavy bleeding", "bahut bleeding", "बहुत खून",
                       "ತೀವ್ರ ರಕ್ತಸ್ರಾವ", "அதிக இரத்தப்போக்கு"),
}
NEG_BEFORE = re.compile(r"(?:^|\s)(?:no|not|without|denies|never|नहीं|नही|"
                        r"(?:do not|don't|did not|didn't) have)\s+(?:any\s+)?$")
NEG_AFTER = re.compile(r"^\s+(?:bilkul\s+)?(?:nahi|nahin|nhi|नहीं|नही|ಇಲ್ಲ|illa|இல்லை|illai|"
                       r"is not present|isn't present)(?:\s|$)")
CLAUSE = re.compile(r"[,.;!?।\n]|\b(?:but|lekin|however|magar)\b|लेकिन|ಆದರೆ|ஆனால்")
DURATION = re.compile(
    r"(?:\d+|\b(?:a|one|two|three|four|five|six|seven|eight|nine|ten|ek|do|teen|char|paanch))\s*"
    r"(?:minutes?|hours?|days?|weeks?|months?|years?|din|ghante|hafte|maheene|दिन|घंटे|हफ्ते|ಮಿನಿಟ್|ದಿನ|ಗಂಟೆ|நாள்|மணி)"
    r"|\b(?:yesterday|since|today|kal se|aaj se|\w+ (?:din|ghante|hafte) se)\b|कल से|आज से|ನಿನ್ನೆಯಿಂದ|ಇಂದಿನಿಂದ|நேற்றிலிருந்து|இன்றிலிருந்து"
)
PAIN = re.compile(r"\b(?:pain|ache|dard|novu|vali)\b|दर्द|ನೋವು|வலி")
SEVERITY = re.compile(r"\b(?:\d{1,2}\s*(?:/|out of)\s*10|mild|moderate|severe)\b|हल्का|बहुत तेज|ತೀವ್ರ|கடுமையான")

COPY = {
    "hinglish": {
        "complaint": "आपको क्या तकलीफ़ है?",
        "duration": "यह तकलीफ़ कब से है?",
        "severity": "दर्द कितना है? एक से दस तक कोई संख्या बताइए।",
        "correction": "कृपया सही जानकारी बताइए।",
        "read_back": "आपकी बात मैंने ऐसे लिखी है। क्या यह सही है?",
        "saved": "आपकी बात डॉक्टर के लिए सहेज दी गई है।",
        "emergency": "यह आपात स्थिति हो सकती है। अभी 112 पर कॉल करें। इस ऐप में जवाब का इंतज़ार न करें।",
        "demo_emergency": "यह एक डेमो है। असली आपात स्थिति में 112 पर कॉल करें।",
    },
    "kanglish": {
        "complaint": "ನಿಮಗೆ ಏನು ತೊಂದರೆ?",
        "duration": "ಈ ತೊಂದರೆ ಯಾವಾಗಿನಿಂದ ಇದೆ?",
        "severity": "ನೋವು ಎಷ್ಟು ಇದೆ? ಒಂದರಿಂದ ಹತ್ತರ ವರೆಗೆ ಒಂದು ಸಂಖ್ಯೆಯನ್ನು ಹೇಳಿ.",
        "correction": "ದಯವಿಟ್ಟು ಸರಿಯಾದ ಮಾಹಿತಿಯನ್ನು ತಿಳಿಸಿ.",
        "read_back": "ನೀವು ಹೇಳಿದ್ದನ್ನು ಹೀಗೆ ದಾಖಲಿಸಿದ್ದೇನೆ. ಇದು ಸರಿಯೇ?",
        "saved": "ನೀವು ಹೇಳಿದ್ದನ್ನು ವೈದ್ಯರಿಗಾಗಿ ಉಳಿಸಲಾಗಿದೆ.",
        "emergency": "ಇದು ತುರ್ತು ಪರಿಸ್ಥಿತಿಯಾಗಿರಬಹುದು. ಈಗಲೇ 112ಕ್ಕೆ ಕರೆ ಮಾಡಿ. ಈ ಆ್ಯಪ್‌ನ ಉತ್ತರಕ್ಕಾಗಿ ಕಾಯಬೇಡಿ.",
        "demo_emergency": "ಇದು ಒಂದು ಪ್ರದರ್ಶನ. ನಿಜವಾದ ತುರ್ತು ಪರಿಸ್ಥಿತಿಯಲ್ಲಿ 112ಕ್ಕೆ ಕರೆ ಮಾಡಿ.",
    },
    "tanglish": {
        "complaint": "உங்களுக்கு என்ன தொந்தரவு?",
        "duration": "இந்தத் தொந்தரவு எப்போதிலிருந்து இருக்கிறது?",
        "severity": "வலி எவ்வளவு இருக்கிறது? ஒன்றிலிருந்து பத்து வரை ஒரு எண்ணைச் சொல்லுங்கள்.",
        "correction": "தயவுசெய்து சரியான தகவலைச் சொல்லுங்கள்.",
        "read_back": "நீங்கள் சொன்னதை இப்படி பதிவு செய்துள்ளேன். இது சரியா?",
        "saved": "நீங்கள் சொன்னது மருத்துவருக்காகச் சேமிக்கப்பட்டுள்ளது.",
        "emergency": "இது அவசர நிலையாக இருக்கலாம். இப்போதே 112 ஐ அழைக்கவும். இந்தச் செயலியின் பதிலுக்காக காத்திருக்க வேண்டாம்.",
        "demo_emergency": "இது ஒரு மாதிரி. உண்மையான அவசர நிலையில் 112 ஐ அழைக்கவும்.",
    },
}


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().replace("’", "'").split())


def scan(text: str) -> list[RedFlagHit]:
    found = {}
    for clause in CLAUSE.split(normalize(text)):
        for concept, phrases in TERMS.items():
            for phrase in phrases:
                for hit in re.finditer(rf"(?<!\w){re.escape(phrase)}(?!\w)", clause):
                    before, after = clause[:hit.start()], clause[hit.end():]
                    if NEG_BEFORE.search(before) or NEG_AFTER.match(after):
                        found.pop(concept, None)
                    else:
                        found[concept] = hit.group()
    hits = []
    for rule, concepts, category, rationale in (
        ("RESP-01", ("breathing",), "respiratory", "Explicit report of inability to breathe."),
        ("STRK-01", ("stroke",), "stroke", "Explicit report of a stroke warning sign."),
        ("CARD-01", ("chest", "sweating"), "cardiac", "Chest pain reported together with sweating."),
        ("OBS-01", ("pregnant", "heavy_bleeding"), "obstetric", "Heavy bleeding reported during pregnancy."),
    ):
        if all(concept in found for concept in concepts):
            hits.append(RedFlagHit(rule_id=rule, category=category, urgency="EMERGENCY",
                                   matched_terms=[found[concept] for concept in concepts],
                                   matched_in="transcript", rationale=rationale))
    return hits


def apply_red_flags(session: Session) -> bool:
    recorded = {flag.rule_id for flag in session.red_flags}
    responses = current_responses(session)
    original = ". ".join(turn.text for turn in responses)
    english = ". ".join(turn.text_en or turn.text for turn in responses)
    # Machine translation may add context, but never cancels a flag in the original.
    for candidate in dict.fromkeys((original, english)):
        for flag in scan(candidate):
            if flag.rule_id not in recorded:
                session.red_flags.append(flag)
                recorded.add(flag.rule_id)
    if session.red_flags:
        session.final_urgency = "EMERGENCY"
    return session.final_urgency == "EMERGENCY"


def current_responses(session: Session) -> list[Turn]:
    return [turn for turn in session.turns if turn.role == "patient"]


def next_question(session: Session, limit: int) -> Literal["duration", "severity"] | None:
    if len(session.asked_questions) >= limit:
        return None
    turns = current_responses(session)
    spoken = normalize(" ".join(f"{turn.text} {turn.text_en or ''}" for turn in turns))
    if "duration" not in session.asked_questions and not DURATION.search(spoken):
        return "duration"
    if "severity" not in session.asked_questions and PAIN.search(spoken) and not SEVERITY.search(spoken):
        return "severity"
    return None
