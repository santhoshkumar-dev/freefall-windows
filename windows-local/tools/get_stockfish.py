"""Fetch Stockfish 19, the strongest open chess program (GPL 3), from its own page at GitHub: 81 MB. Freefall then plays chess with it.

  python tools/get_stockfish.py
"""
import hashlib
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

URL = "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-windows-x86-64-universal.zip"
SHA = "3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7"

if __name__ == "__main__":
    folder = Path(__file__).resolve().parents[1] / "stockfish"
    with urllib.request.urlopen(URL, timeout=60) as answer:
        data = answer.read()
    if hashlib.sha256(data).hexdigest() != SHA:
        sys.exit("This is not the file that is expected. Nothing of it was used.")
    with zipfile.ZipFile(io.BytesIO(data)) as pack:
        for name in pack.namelist():
            inside = Path(*Path(name).parts[1:])
            if not name.endswith("/") and ".." not in inside.parts and inside.parts:
                (folder / inside).parent.mkdir(parents=True, exist_ok=True)
                (folder / inside).write_bytes(pack.read(name))
    print("Ready:", next(folder.glob("**/*.exe")).name)
