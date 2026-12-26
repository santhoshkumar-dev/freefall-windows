"""The microphone, without what the loudspeaker of this PC plays. Windows can take that out (echo cancellation), and it does when a program says that it is for speech. It also takes away noise
then, which the ear does not need in a quiet room. So both ways are open, and the cleaned one counts only while this PC makes a sound. Everything stays on this PC."""

from __future__ import annotations

import array
import ctypes as c
import time
import uuid

P, ORDINARY, SPEECH = c.c_void_p, 0, 9
RATE, CHUNK = 16000, 3200  # 100 ms
LOOKS, AFTER = (
    0.25,
    1.5,
)  # seconds between two looks whether something plays, and how long the cleaned way still counts after it
ECHO = uuid.UUID("6f64adbe-8211-11e2-8c70-2c27d7f001fa").bytes_le


class _Wave(c.Structure):
    _pack_ = 1
    _fields_ = [
        ("tag", c.c_uint16),
        ("channels", c.c_uint16),
        ("rate", c.c_uint32),
        ("bps", c.c_uint32),
        ("align", c.c_uint16),
        ("bits", c.c_uint16),
        ("extra", c.c_uint16),
    ]


class _Header(c.Structure):
    _fields_ = [
        ("data", P),
        ("size", c.c_uint32),
        ("used", c.c_uint32),
        ("user", P),
        ("flags", c.c_uint32),
        ("loops", c.c_uint32),
        ("next", P),
        ("reserved", P),
    ]


class Plain:
    """The old way to the microphone, which every Windows knows. Asking on the thread of the window keeps all of its buffers in one place."""

    def __init__(self):
        self.silent = 0.0  # seconds of nothing but zeros up to now: a muted microphone, no room is that quiet
        self.api = c.windll.winmm
        self.handle = P()
        self.queue = []
        self.headers = []
        fmt = _Wave(1, 1, 16000, 32000, 2, 16, 0)
        if self.api.waveInOpen(c.byref(self.handle), c.c_uint32(-1), c.byref(fmt), 0, 0, 0):
            raise OSError("16 kHz microphone unavailable")
        try:
            for _ in range(24):
                buf = c.create_string_buffer(3200)
                hdr = _Header(c.addressof(buf), len(buf))
                self.command("waveInPrepareHeader", hdr)
                self.headers.append((hdr, buf))
                self.enqueue(hdr)
            if self.api.waveInStart(self.handle):
                raise OSError("Could not start microphone")
        except Exception:
            self.close()
            raise

    def command(self, name, hdr):
        if getattr(self.api, name)(self.handle, c.byref(hdr), c.sizeof(hdr)):
            raise OSError(name)

    def enqueue(self, hdr):
        hdr.used = 0
        self.command("waveInAddBuffer", hdr)
        self.queue.append(hdr)

    def read(self, last=False):
        if last:
            self.api.waveInReset(self.handle)
        data = bytearray()
        while self.queue and self.queue[0].flags & 1:
            h = self.queue.pop(0)
            data.extend(c.string_at(h.data, min(h.used, h.size)))
            if not last:
                self.enqueue(h)
        if data:
            self.silent = self.silent + len(data) / 32000 if data.count(0) == len(data) else 0.0
        return data

    def close(self):
        if self.handle:
            self.api.waveInReset(self.handle)
            for hdr, _ in self.headers:
                self.api.waveInUnprepareHeader(self.handle, c.byref(hdr), c.sizeof(hdr))
            self.api.waveInClose(self.handle)
            self.handle = P()


def _guid(text):
    return uuid.UUID(text).bytes_le


def _call(ptr, n, types=(), *args):
    """A method of a COM interface. Below zero is an error."""
    if not ptr:
        raise OSError("no interface")
    done = c.WINFUNCTYPE(c.c_long, P, *types)(c.cast(c.cast(ptr, c.POINTER(P))[0], c.POINTER(P))[n])(ptr, *args)
    if done < 0:
        raise OSError(f"audio 0x{done & 0xFFFFFFFF:08x}")
    return done


def _release(ptr):
    if ptr:
        c.WINFUNCTYPE(c.c_ulong, P)(c.cast(c.cast(ptr, c.POINTER(P))[0], c.POINTER(P))[2])(ptr)


class _Format(c.Structure):
    _pack_ = 1
    _fields_ = [
        ("tag", c.c_ushort),
        ("channels", c.c_ushort),
        ("rate", c.c_uint),
        ("bytes", c.c_uint),
        ("align", c.c_ushort),
        ("bits", c.c_ushort),
        ("extra", c.c_ushort),
    ]


class _Kind(c.Structure):
    _fields_ = [("size", c.c_uint), ("offload", c.c_int), ("category", c.c_int), ("options", c.c_int)]


class _Effect(c.Structure):
    _fields_ = [("id", c.c_ubyte * 16), ("can", c.c_int), ("state", c.c_int)]


class Stream:
    """One way to the microphone that Windows calls the usual one. 16 kHz, one channel."""

    def __init__(self, category):
        ole = c.WinDLL("ole32")
        self.client, self.taker, self.volume = P(), P(), P()
        devices, device = P(), P()
        ole.CoInitializeEx(None, 2)  # the window has done that already. Then it changes nothing
        try:
            if (
                ole.CoCreateInstance(
                    _guid("bcde0395-e52f-467c-8e3d-c4579291692e"),
                    None,
                    1,
                    _guid("a95664d2-9614-4f35-a746-de8db63617e6"),
                    c.byref(devices),
                )
                < 0
            ):
                raise OSError("no audio")
            _call(devices, 4, (c.c_int, c.c_int, P), 1, 0, c.byref(device))
            _call(
                device,
                3,
                (P, c.c_ulong, P, P),
                _guid("726778cd-f60a-4eda-82de-e47610cd78aa"),
                23,
                None,
                c.byref(self.client),
            )
            _call(
                device,
                3,
                (P, c.c_ulong, P, P),
                _guid("5cdf2c82-841e-4546-9722-0cf74078229a"),
                23,
                None,
                c.byref(self.volume),
            )
            _call(self.client, 16, (P,), c.byref(_Kind(c.sizeof(_Kind), 0, category, 0)))
            form = _Format(1, 1, RATE, 2 * RATE, 2, 16, 0)
            _call(
                self.client,
                3,
                (c.c_int, c.c_ulong, c.c_longlong, c.c_longlong, P, P),
                0,
                0x88000000,
                20_000_000,
                0,
                c.byref(form),
                None,
            )  # Windows converts, and keeps two seconds
            _call(self.client, 14, (P, P), _guid("c8adbd64-e71e-48a0-a4de-185c395cd317"), c.byref(self.taker))
            if category == SPEECH and not self.cleans(ole):
                raise OSError("no echo cancellation")
            _call(self.client, 10)
        except OSError:
            self.close()
            raise
        finally:
            _release(device)
            _release(devices)

    def cleans(self, ole):
        """Whether Windows takes the sound of the loudspeaker out here."""
        manager, some, count = P(), P(), c.c_uint()
        try:
            _call(self.client, 14, (P, P), _guid("4460b3ae-4b44-4527-8676-7548a8acd260"), c.byref(manager))
            _call(manager, 5, (P, P), c.byref(some), c.byref(count))
            return (
                any(bytes(one.id) == ECHO and one.state for one in (_Effect * count.value).from_address(some.value))
                if some.value and count.value
                else False
            )
        except OSError:
            return False  # a Windows that is older than that
        finally:
            if some.value:
                ole.CoTaskMemFree(some)
            _release(manager)

    def read(self):
        out, size, data, flags = bytearray(), c.c_uint(), P(), c.c_ulong()
        while True:
            _call(self.taker, 5, (P,), c.byref(size))
            if not size.value:
                return out
            _call(self.taker, 3, (P, P, P, P, P), c.byref(data), c.byref(size), c.byref(flags), None, None)
            out += bytes(2 * size.value) if flags.value & 2 or not data.value else c.string_at(data, 2 * size.value)
            _call(self.taker, 4, (c.c_uint,), size.value)

    def muted(self):
        """Whether the microphone is turned off in Windows."""
        off = c.c_int()
        _call(self.volume, 15, (P,), c.byref(off))
        return bool(off.value)

    def close(self):
        if self.client:
            try:
                _call(self.client, 11)
            except OSError:
                pass
        for name in ("taker", "volume", "client"):
            _release(getattr(self, name))
            setattr(self, name, P())


def _loud():
    from ffdrive.steps import loud

    return loud()


def level(sound):
    return (sum(v * v for v in sound) / max(1, len(sound))) ** 0.5


class Microphone:
    """Both ways in one. `read` gives what has come since the last time, always whole frames of 100 ms."""

    def __init__(self, *, streams=Stream, loud=_loud, plain=Plain):
        self.silent, self.loud, self.clean = 0.0, loud, True  # the last: the setting
        self.usual = self.cleaned = None
        self.sound, self.better = bytearray(), bytearray()
        self.looked = self.until = self.asked = 0.0
        self.shares, self.share = [], 1.0  # how loud the voice is on the usual way, against the cleaned one
        self.off = False
        self.old = None
        try:
            self.cleaned = streams(SPEECH)
            self.usual = streams(ORDINARY)
        except OSError:  # there is no such thing on this PC
            self.close()
        if not self.usual:
            self.old = plain()

    @property
    def cleaning(self):
        """Whether the cleaned way counts at the moment."""
        return bool(self.usual and self.clean and time.monotonic() < self.until)

    def read(self, last=False):
        if self.old:
            data = self.old.read(last)
            self.silent = self.old.silent
            return data
        now = time.monotonic()
        if now - self.looked > LOOKS:
            self.looked = now
            if self.loud():
                self.until = now + AFTER
        self.sound += self.usual.read()
        self.better += self.cleaned.read()
        size = min(len(self.sound), len(self.better)) // CHUNK * CHUNK
        if (
            len(self.sound) - len(self.better) > 5 * CHUNK
        ):  # the cleaned way has stopped: then the usual one goes on alone
            size, self.better = len(self.sound) // CHUNK * CHUNK, bytearray(len(self.sound))
            self.until = 0.0
        out = bytearray()
        for at in range(0, size, CHUNK):
            out += self.pick(self.sound[at : at + CHUNK], self.better[at : at + CHUNK])
        del self.sound[:size], self.better[:size], self.better[: -20 * CHUNK]
        if (
            now - self.asked > 1
        ):  # nothing but zeros is normal here: the noise is gone. So Windows is asked whether it is turned off
            self.asked, self.off = now, self.usual.muted()
        self.silent = self.silent + size / (2 * RATE) if self.off else 0.0
        return out

    def pick(self, usual, cleaned):
        """One frame. The cleaned one is made as loud as the usual one: the ear tells near from far by that."""
        good = array.array("h", bytes(cleaned))
        if not self.cleaning:
            here, there = level(array.array("h", bytes(usual))), level(good)
            if here > 300 and there > 100:  # a voice
                self.shares = [*self.shares, here / there][-40:]
                self.share = min(4.0, max(0.1, sorted(self.shares)[len(self.shares) // 2]))
            return usual
        if abs(self.share - 1) < 0.05:
            return cleaned
        return array.array("h", (max(-32768, min(32767, round(v * self.share))) for v in good)).tobytes()

    def close(self):
        for one in (self.usual, self.cleaned, self.old):
            if one:
                one.close()
        self.usual = self.cleaned = self.old = None
