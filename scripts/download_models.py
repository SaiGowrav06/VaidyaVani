"""Prepare a public Whisper model for local inference."""
import argparse
from pathlib import Path

from huggingface_hub import snapshot_download


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", choices=("tiny", "base", "small"), default="small")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = args.output or Path(__file__).resolve().parents[1] / "models" / f"whisper-{args.size}"
    path = snapshot_download(
        repo_id=f"Systran/faster-whisper-{args.size}",
        local_dir=output,
        allow_patterns=["model.bin", "config.json", "tokenizer.json", "preprocessor_config.json", "vocabulary.txt"],
        token=False,
    )
    print(f"Local Whisper model prepared at {path}")


if __name__ == "__main__":
    main()
