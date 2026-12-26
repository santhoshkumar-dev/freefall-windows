"""Reads what stands on the screen, on this PC and in a few hundredths of a second. The big model needs a whole second to look at a picture. That is too long for
a word that is gone after half of one, or for numbers that have to be clicked at once.

Two small networks (PP-OCR, Apache 2.0) do it on the processor: one finds the lines of text, the other reads them. Nothing leaves the PC.
Without them, or without numpy, OpenCV and ONNX Runtime, `able()` says no, and Freefall works as before.
"""

from __future__ import annotations

import threading
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "models" / "reading"
PACKAGES = FOLDER.parents[1] / "app" / "brain" / "python" / "Lib" / "site-packages"  # of the Python that runs the tasks
FIND, READ = "PP-OCRv6_det_small.onnx", "PP-OCRv6_rec_small.onnx"
HIGH = 48  # the height of a line for the reader
LONG = 960  # the longest side of a picture for the finder. Larger ones take longer and find no more
SURE = 0.3  # from here on a dot belongs to a text
THREADS = 4
_LOCK = threading.Lock()


def able():
    """Whether everything is there that reading needs. The desk asks this too, and it runs with another Python: so it is looked for on the disk."""
    return all((FOLDER / name).is_file() for name in (FIND, READ)) and all(
        (PACKAGES / name).is_dir() for name in ("numpy", "cv2", "onnxruntime")
    )


@lru_cache(None)
def load():
    """The large libraries."""
    import cv2
    import numpy  # noqa: F401
    import onnxruntime  # noqa: F401

    cv2.setNumThreads(4)


@lru_cache(None)
def _network(name):
    load()
    import onnxruntime as ort

    how = ort.SessionOptions()
    how.intra_op_num_threads, how.inter_op_num_threads = THREADS, 1
    how.add_session_config_entry(
        "session.intra_op.allow_spinning", "0"
    )  # it does not keep the processor busy while there is nothing to read
    how.log_severity_level = 3
    return ort.InferenceSession(str(FOLDER / name), how, providers=["CPUExecutionProvider"])


@lru_cache(None)
def _letters():
    """(the letters that may come out, their places in what the network says). It knows Chinese as well, and would take an 8 for one of its signs."""
    import numpy as np

    every = [""] + _network(READ).get_modelmeta().custom_metadata_map["character"].split("\n") + [" "]

    def plain(one):
        return len(one) == 1 and (32 <= ord(one) < 127 or 0xC0 <= ord(one) < 0x250 or one in "€£°×÷")

    places = np.array([n for n, one in enumerate(every) if n == 0 or plain(one)])
    return [every[n] for n in places], places


def warm():
    """Load both and use them once. The first time takes a second."""
    load()
    import numpy as np

    blank = np.full((40, 120, 3), 255, np.uint8)
    lines([blank])
    where(blank)


def lines(pictures, digits=False):
    """[(text, how sure)] of pictures that hold one line each: numpy, height x width x 3. All at once: ten take about as long as one. `digits`: only numbers can be in them."""
    import cv2
    import numpy as np

    if not pictures:
        return []
    wide = [max(1, round(HIGH * one.shape[1] / one.shape[0])) for one in pictures]
    out = [None] * len(pictures)
    order = sorted(
        range(len(pictures)), key=lambda n: wide[n]
    )  # long lines beside long ones: the short ones would have to wait for them
    letters, places = _letters()
    allowed = np.array([not digits or n == 0 or one in "0123456789.,-+%:/ " for n, one in enumerate(letters)])
    while order:
        some, order = order[:24], order[24:]
        while len(some) > 1 and wide[some[-1]] > 3 * wide[some[0]] + 160:
            order.insert(0, some.pop())
        room = max(HIGH, max(wide[n] for n in some))
        batch = np.zeros((len(some), 3, HIGH, room), np.float32)
        for k, n in enumerate(some):
            one = pictures[n]
            small = cv2.resize(
                one, (wide[n], HIGH), interpolation=cv2.INTER_AREA if one.shape[0] > HIGH else cv2.INTER_CUBIC
            )
            batch[k, :, :, : wide[n]] = small.transpose(2, 0, 1).astype(np.float32) / 127.5 - 1
        net = _network(READ)
        with _LOCK:
            said = net.run(None, {net.get_inputs()[0].name: batch})[0]
        said = said[:, :, places][:, :, allowed]
        best, sure = said.argmax(2), said.max(2)
        signs = [one for one, yes in zip(letters, allowed) if yes]
        for k, n in enumerate(some):
            keep = (best[k] != 0) & np.concatenate(([True], best[k][1:] != best[k][:-1]))
            out[n] = (
                "".join(signs[i] for i in best[k][keep]).strip(),
                float(sure[k][keep].mean()) if keep.any() else 0.0,
            )
    return out


def where(picture):
    """[(left, top, right, bottom)] of every line of text in a picture, in reading order."""
    import cv2
    import numpy as np

    high, wide = picture.shape[:2]
    k = min(1.0, LONG / max(high, wide))
    if max(high, wide) < 320:
        k = min(2.0, 320 / max(high, wide))  # a small field is made larger: the finder was made for photos
    h, w = (max(32, round(side * k / 32) * 32) for side in (high, wide))
    small = (
        cv2.resize(picture, (w, h), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR).astype(np.float32)
        / 255
    )
    small = ((small - (0.485, 0.456, 0.406)) / (0.229, 0.224, 0.225)).astype(np.float32).transpose(2, 0, 1)[None]
    net = _network(FIND)
    with _LOCK:
        heat = net.run(None, {net.get_inputs()[0].name: small})[0][0, 0]
    count, _, parts, _ = cv2.connectedComponentsWithStats((heat > SURE).astype(np.uint8))
    found = []
    for l, t, a, b, size in parts[1:count]:
        if a < 3 or b < 3 or size < 0.3 * a * b or heat[t : t + b, l : l + a].max() < 0.5:
            continue
        room = 1.6 * a * b / (2 * (a + b))  # the network marks the middle of a line only
        found.append(
            (
                max(0, int((l - room) * wide / w)),
                max(0, int((t - room) * high / h)),
                min(wide, int((l + a + room) * wide / w) + 1),
                min(high, int((t + b + room) * high / h) + 1),
            )
        )
    return in_order(found)


def in_order(boxes):
    """Boxes as one reads them: line by line, from the left to the right."""
    rows = []
    for box in sorted(boxes, key=lambda one: one[1] + one[3]):
        middle = (box[1] + box[3]) / 2
        row = next(
            (
                row
                for row in rows
                if row[-1][1] <= middle <= row[-1][3] or box[1] <= (row[-1][1] + row[-1][3]) / 2 <= box[3]
            ),
            None,
        )
        if row is not None:
            row.append(box)
        else:
            rows.append([box])
    return [box for row in rows for box in sorted(row)]


def texts(picture, digits=False):
    """[(text, (left, top, right, bottom), how sure)] of all that is written in a picture."""
    boxes = where(picture)
    return [
        (text, box, sure)
        for box, (text, sure) in zip(boxes, lines([picture[t:b, l:r] for l, t, r, b in boxes], digits))
        if text and sure > 0.4
    ]
