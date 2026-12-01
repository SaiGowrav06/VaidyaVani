import io
import os
import shutil
import subprocess
import wave
from pathlib import Path

VOICES = {"hinglish": "hi", "kanglish": "kn", "tanglish": "ta"}


def find_espeak(root: Path) -> str | None:
    configured = os.getenv("ESPEAK_NG_PATH")
    if configured:
        path = (root / configured).resolve()
        return str(path) if path.is_file() else None
    runtime = root / "models" / "espeak-ng"
    for bundled in (runtime / "espeak-ng.exe", runtime / "eSpeak NG" / "espeak-ng.exe"):
        if bundled.is_file():
            return str(bundled)
    return shutil.which("espeak-ng")


def synthesize(executable: str, text: str, lang: str) -> bytes:
    directory = Path(executable).parent
    voice_data = [f"--path={directory}"] if (directory / "espeak-ng-data").is_dir() else []
    response = subprocess.run(
        [executable, *voice_data, "-v", VOICES[lang], "-b", "1", "--stdout", "--stdin"],
        input=text.encode("utf-8"), capture_output=True, timeout=10, check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    # eSpeak writes an open-ended size on stdout. Rewrite it using the PCM length
    # so browsers can seek, show the real duration and fire the end event.
    output = io.BytesIO()
    try:
        with wave.open(io.BytesIO(response.stdout), "rb") as source, wave.open(output, "wb") as target:
            target.setparams(source.getparams())
            frames = source.readframes(len(response.stdout))
            if not frames:
                raise ValueError("The offline voice provider returned empty audio")
            target.writeframes(frames)
    except (wave.Error, EOFError) as exc:
        raise ValueError("The offline voice provider returned invalid WAV audio") from exc
    return output.getvalue()
