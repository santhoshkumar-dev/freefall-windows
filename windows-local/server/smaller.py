"""Makes the model faster on a processor, in two ways.

The part that writes the words is read from memory once for every piece of a word: its weights get about 4 bits instead of 8. The part that listens stays as it is.
And the model can go on behind words that it has read already, while somebody was still talking. For that transcribe.cpp looks for the pieces of words of each language.
This model has the same ones for all of them, under the name “multilingual”, so each language is told where they are.

  python smaller.py MODEL.gguf TARGET.gguf LIBRARY            LIBRARY: libggml-base.so or ggml-base.dll of transcribe.cpp. Needs numpy.
"""

import ctypes
import re
import struct
import sys

import numpy as np

SIZES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}  # bytes of the plain types in a GGUF file
F32, F16, Q8, Q4K = 0, 1, 8, 12
ROOM = {F32: (1, 4), F16: (1, 2), Q8: (32, 34), Q4K: (256, 144)}  # numbers in a block, and its bytes
LISTS = b"stt.canary.tokenizer.lang_"
SMALLER = re.compile(rb"dec\.layer\.\d+\..*\.weight")


def smaller(source, target, library):
    base = ctypes.CDLL(library)
    base.ggml_quantize_chunk.restype = ctypes.c_size_t
    base.ggml_quantize_chunk.argtypes = [
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int64,
        ctypes.c_int64,
        ctypes.c_int64,
        ctypes.c_void_p,
    ]
    data = np.memmap(source, np.uint8, "r")
    at, align = 24, 32
    magic, _, tensors, keys = struct.unpack("<4sIQQ", data[:24].tobytes())
    if magic != b"GGUF":
        sys.exit("This is no model file.")

    def number(form):
        nonlocal at
        size = struct.calcsize(form)
        (value,) = struct.unpack(form, data[at : at + size].tobytes())
        at += size
        return value

    def text():
        nonlocal at
        size = number("<Q")
        at += size
        return data[at - size : at].tobytes()

    told, languages, lists = [], [], {}
    for _ in range(keys):
        since = at
        name, kind = text(), number("<I")
        if kind == 8:
            text()
        elif kind == 9:
            of, many = number("<I"), number("<Q")
            values = [text() for _ in range(many)] if of == 8 else None
            if of != 8:
                values = (
                    np.frombuffer(data[at : at + SIZES[of] * many].tobytes(), "<i4").tolist()
                    if name.startswith(LISTS)
                    else None
                )
                at += SIZES[of] * many
            if name.startswith(LISTS):
                lists[name] = values
        else:
            if name == b"general.alignment":
                align = struct.unpack("<I", data[at : at + 4].tobytes())[0]
            at += SIZES[kind]
        if found := re.fullmatch(rb"stt\.canary\.special\.lang\.(\w+)_id", name):
            languages.append(found[1])
        told.append((name, data[since:at].tobytes()))
    codes, starts, sizes = (lists[LISTS + end] for end in (b"codes", b"offsets", b"sizes"))
    shared = codes.index(b"multilingual")
    more = [code for code in languages if code not in codes]
    new = {
        LISTS + b"codes": (8, codes + more),
        LISTS + b"offsets": (5, starts + [starts[shared]] * len(more)),
        LISTS + b"sizes": (5, sizes + [sizes[shared]] * len(more)),
    }
    head = bytearray(data[:24].tobytes())
    for name, raw in told:
        if name in new:
            of, values = new[name]
            raw = (
                struct.pack("<Q", len(name))
                + name
                + struct.pack("<IIQ", 9, of, len(values))
                + b"".join(
                    struct.pack("<Q", len(value)) + value if of == 8 else struct.pack("<i", value) for value in values
                )
            )
        head += raw
    ahead, parts = at - len(head), []  # the list of the weights begins so many bytes earlier than before
    for _ in range(tensors):
        name = text()
        dims = [number("<Q") for _ in range(number("<I"))]
        where = at
        kind, offset = number("<I"), number("<Q")
        parts.append((name, dims, kind, offset, where))
    start = -(-at // align) * align
    head += data[len(head) + ahead : at].tobytes()
    head += bytes(-len(head) % align)
    begin, now = len(head), 0
    with open(target, "wb") as out:
        out.write(head)
        for name, dims, kind, offset, where in sorted(parts, key=lambda part: part[3]):
            many, (block, size) = int(np.prod(dims)), ROOM[kind]
            raw = data[start + offset : start + offset + many // block * size]
            if kind == Q8 and SMALLER.fullmatch(name) and dims[0] % 256 == 0:
                blocks = raw.reshape(-1, 34)
                plain = (
                    blocks[:, 2:].astype(np.int8).astype(np.float32)
                    * blocks[:, :2].copy().view("<f2").astype(np.float32)
                ).reshape(-1)
                kind, made = Q4K, np.empty(many // 256 * 144, np.uint8)
                if (
                    base.ggml_quantize_chunk(
                        Q4K, plain.ctypes.data, made.ctypes.data, 0, many // dims[0], dims[0], None
                    )
                    != made.size
                ):
                    sys.exit("The library has made something else than expected.")
                raw = made
            struct.pack_into("<IQ", head, where - ahead, kind, now)
            out.write(raw.tobytes())
            gap = -raw.size % align
            out.write(bytes(gap))
            now += raw.size + gap
        out.seek(0)
        out.write(head)
    print(f"{data.size >> 20} MB before, {(begin + now) >> 20} MB now")


if __name__ == "__main__":
    smaller(*sys.argv[1:4])
