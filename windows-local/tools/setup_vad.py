"""Explicit, hash-pinned installation. Never called from the microphone path."""

import sys
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ffdesk.silero import MODEL, valid


def install():
    if valid(MODEL):
        return
    if MODEL.exists():
        raise ValueError("Existing Silero file failed verification. Preserve it before installing.")
    MODEL.parent.mkdir(exist_ok=True)
    url = "https://huggingface.co/ggml-org/whisper-vad/resolve/9ffd54a1e1ee413ddf265af9913beaf518d1639b/" + MODEL.name
    with TemporaryDirectory(dir=MODEL.parent) as temp:
        part = Path(temp) / MODEL.name
        subprocess.run(
            [
                "curl.exe",
                "-q",
                "-fsSL",
                "--proto",
                "=https",
                "--max-time",
                "90",
                "--max-filesize",
                "885098",
                "-o",
                str(part),
                url,
            ],
            check=True,
        )
        if not valid(part):
            raise ValueError("Silero checksum mismatch")
        part.rename(MODEL)


if __name__ == "__main__":
    install()
    print("Verified", MODEL.name)
