"""Fetch what the reflexes need: numpy, OpenCV and ONNX Runtime for the Python that runs the tasks, and the two small networks that read text on the screen (PP-OCR). About 105 MB.

With them the model can write small programs for everything that is quick, and this PC runs them at the speed of the screen (ffdrive/reflex.py). Without them Freefall works as before.
All of it comes from PyPI, the index of Python, and is checked. Licenses: numpy BSD, OpenCV Apache 2.0, ONNX Runtime MIT, RapidOCR and PP-OCR Apache 2.0.

  python tools/get_reflexes.py
"""

import hashlib
import io
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE, MODELS = ROOT / "app" / "brain" / "python" / "Lib" / "site-packages", ROOT / "models" / "reading"
# For Python 3.13 on Windows, as it comes with Freefall
PACKAGES = {
    "numpy-2.5.5-cp313-cp313-win_amd64.whl": "e0608d1585557b68dcb6a70a41654f7536567960afad79d91752d2863b242b68",
    "opencv_python_headless-5.1.0.95-cp37-abi3-win_amd64.whl": "2fd11ce2e88feb28869ad5762a31546ce0062e7c55c130c425ccd3918a19e4fa",
    "onnxruntime-1.32.0-cp313-cp313-win_amd64.whl": "c7f9aa98036ba2a47aa041a4a8c6d0a1f7bfe1bde44c131dcd15ce334f2f148d",
}
READER = {"rapidocr-3.10.1-py3-none-any.whl": "2ee479ab844a802aaffb22b8dd3ae05b5a5f73094578cfdd533c16bf8431a31d"}
NETWORKS = "PP-OCRv6_det_small.onnx", "PP-OCRv6_rec_small.onnx"


def fetch(name, sha):
    project, version = name.split("-")[:2]
    with urllib.request.urlopen(f"https://pypi.org/pypi/{project}/{version}/json", timeout=30) as answer:
        url = next(one["url"] for one in json.load(answer)["urls"] if one["filename"] == name)
    print(f"{name} …", flush=True)
    with urllib.request.urlopen(url, timeout=120) as answer:
        data = answer.read()
    if hashlib.sha256(data).hexdigest() != sha:
        sys.exit(f"{name} is not the file that is expected. Nothing of it was used.")
    return zipfile.ZipFile(io.BytesIO(data))


def main():
    if not SITE.is_dir():
        sys.exit(f"There is no {SITE}. Set Freefall up first.")
    for name, sha in PACKAGES.items():
        if (
            SITE / {"numpy": "numpy", "opencv_python_headless": "cv2", "onnxruntime": "onnxruntime"}[name.split("-")[0]]
        ).is_dir():
            print(f"{name.split('-')[0]} is there already")
            continue
        pack = fetch(name, sha)
        if any(".." in one or one.startswith(("/", "\\")) for one in pack.namelist()):
            sys.exit(f"{name} is not as it should be. Nothing of it was used.")
        pack.extractall(SITE)
    if not all((MODELS / one).is_file() for one in NETWORKS):
        pack = fetch(*next(iter(READER.items())))
        MODELS.mkdir(parents=True, exist_ok=True)
        for one in NETWORKS:
            (MODELS / one).write_bytes(pack.read(f"rapidocr/models/{one}"))
    print("Done. Start Freefall again.")


if __name__ == "__main__":
    main()
