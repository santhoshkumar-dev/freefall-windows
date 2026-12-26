"""Fetch the ear of Freefall. It understands English and 26 languages of India, each with English in the same sentence: the speech model (1.4 GB) and the program that runs it (18 MB).

Built with Indic-Transcribe-Flex from Bodhan AI / AI4Bharat. The model is under the Indic Open Model License 1.0, transcribe.cpp under the MIT license.

  python tools/get_languages.py
"""

import hashlib
import io
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = "https://github.com/handy-computer/transcribe.cpp/releases/download/v0.6.0/"
MODEL = "https://huggingface.co/paribompally/indic-transcribe-flex-gguf/resolve/main/"
SHA = "1084edcfe3abc21c413ae956580d761f844baf4d687d385c94b09a54fe57e2ab"
KEY = b"stt.canary.special.noitn_id"
PARTS = {
    "transcribe-native-0.6.0-windows-x86_64-cpu-vulkan.tar.gz": "d30604227513b5b6545544940806379b5d4e2349efd47265d4db6611cdab453f",
    "transcribe_cpp-0.6.0-py3-none-any.whl": "ff3d52a1ae704163a5340ff19c92842b8a9906ca44e1d87e4c5c2178b596d85f",
}


def small(url, sha=""):
    with urllib.request.urlopen(url, timeout=60) as answer:
        data = answer.read()
    if sha and hashlib.sha256(data).hexdigest() != sha:
        sys.exit(f"{url.rsplit('/', 1)[1]} is not the file that is expected. Nothing of it was used.")
    return data


def runtime(folder):
    """The libraries, their licenses and the Python side of it."""
    native, wheel = (small(RUNTIME + name, sha) for name, sha in PARTS.items())
    folder.mkdir(exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(native)) as pack:
        for member in pack.getmembers():
            inside = Path(*Path(member.name).parts[1:])
            if (
                member.isfile()
                and ".." not in inside.parts
                and (inside.suffix == ".dll" or inside.parts[0] == "licenses")
            ):
                (folder / inside).parent.mkdir(parents=True, exist_ok=True)
                (folder / inside).write_bytes(pack.extractfile(member).read())
    with zipfile.ZipFile(io.BytesIO(wheel)) as pack:
        for name in pack.namelist():
            if name.startswith("transcribe_cpp/") and name.endswith(".py") and ".." not in name:
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_bytes(pack.read(name))
    for name in ("Bodhan_AI_Open_Model_License.md", "indic-open-license.md"):
        (folder / "licenses" / name).write_bytes(small(MODEL + name))


def model(target):
    """The model, with the mark for “mixed” writing: English words in Latin letters, the others in their own. transcribe.cpp cannot ask for that by itself."""
    part, seen, done = target.with_suffix(".part"), hashlib.sha256(), 0
    target.parent.mkdir(exist_ok=True)
    with (
        urllib.request.urlopen(MODEL + "indic-transcribe-flex-Q8_0.gguf", timeout=60) as answer,
        open(part, "wb") as out,
    ):
        size = int(answer.headers.get("Content-Length") or 0)
        while block := answer.read(1 << 20):
            out.write(block)
            seen.update(block)
            done += len(block)
            print(f"\r{done >> 20} of {size >> 20} MB", end="", flush=True)
    print()
    if seen.hexdigest() != SHA:
        part.unlink()
        sys.exit("The model did not arrive as it should. Please try again.")
    with open(part, "r+b") as file:
        at = file.read(3_000_000).index(KEY) + len(KEY) + 4  # behind the name stands the type, then the number
        file.seek(at)
        if file.read(4) != (9).to_bytes(4, "little"):
            sys.exit("The model has another form than expected.")
        file.seek(at)
        file.write((8).to_bytes(4, "little"))
    shutil.move(part, target)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    program, weights = ROOT / "indic/transcribe.dll", ROOT / "models/Indic-Transcribe-flex-mixed-Q8_0.gguf"
    if not program.exists():
        print("The program …")
        runtime(program.parent)
    if not weights.exists():
        print("The model …")
        model(weights)
    print("Ready. Choose your language in Settings → Voice.")
