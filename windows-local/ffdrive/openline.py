"""The open line to the model: a WebSocket that stays open between two questions.

A question needs no new greeting there, and the answer comes word by word. That is a tenth of a second less for each question, and the
pointer can set out while the end of the answer is still being written. Whatever this line cannot do goes the normal way, over HTTPS.

Nothing is asked to be stored. The other side remembers the last answer of a line in its memory as long as the line is open, so it is
closed after a few minutes without a question, and opened again as soon as somebody begins to speak.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import select
import socket
import ssl
import struct
import threading
import time
from urllib.parse import urlsplit

from .cloud import Kept, refusal, unreachable

LARGEST = 8 * 1024 * 1024
TEXT, BYE, PING, PONG = 1, 8, 9, 10


class Closed(ConnectionError):
    """The other side has hung up, or it wants a new line."""


class Refused(Exception):
    """There was no greeting: this address has no open line, or the key does not fit."""

    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.status = status


class Wire:
    """A WebSocket for texts, as small as it can be. Python brings none of its own."""

    def __init__(self, host, path, headers, timeout):
        key = base64.b64encode(os.urandom(16)).decode()
        raw = socket.create_connection((host, 443), timeout)
        try:
            raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
        except BaseException:
            raw.close()
            raise
        self.rest = b""
        try:
            lines = {
                "Host": host,
                "Upgrade": "websocket",
                "Connection": "Upgrade",
                "Sec-WebSocket-Key": key,
                "Sec-WebSocket-Version": "13",
                **headers,
            }
            self.sock.sendall(
                (
                    f"GET {path} HTTP/1.1\r\n"
                    + "".join(f"{name}: {value}\r\n" for name, value in lines.items())
                    + "\r\n"
                ).encode("latin-1")
            )
            while b"\r\n\r\n" not in self.rest:
                self._more()
                if len(self.rest) > 65536:
                    raise Closed()
            head, self.rest = self.rest.split(b"\r\n\r\n", 1)
            status = re.match(rb"HTTP/1\.\d (\d{3})", head)
            if not status or status[1] != b"101":
                raise Refused(int(status[1]) if status else 0)
            proof = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
            if not re.search(rb"(?im)^sec-websocket-accept:\s*" + re.escape(proof) + rb"\s*$", head):
                raise Refused(0)
        except BaseException:
            self.sock.close()
            raise

    def _more(self):
        got = self.sock.recv(65536)
        if not got:
            raise Closed()
        self.rest += got

    def _put(self, kind, data):
        size, mask = len(data), os.urandom(4)
        head = (
            bytes([128 | size])
            if size < 126
            else b"\xfe" + struct.pack(">H", size)
            if size < 65536
            else b"\xff" + struct.pack(">Q", size)
        )
        cover = (mask * (size // 4 + 1))[:size]
        self.sock.sendall(
            bytes([128 | kind])
            + head
            + mask
            + (int.from_bytes(data, "big") ^ int.from_bytes(cover, "big")).to_bytes(size, "big")
        )

    def _frame(self):
        """(kind, content, whether it is the last part). Nothing is taken away before all of it is there."""
        while True:
            b, size, at = self.rest, None, 2
            if len(b) > 1:
                size = b[1] & 127
                if size == 126:
                    size, at = (struct.unpack(">H", b[2:4])[0] if len(b) > 3 else None), 4
                elif size == 127:
                    size, at = (struct.unpack(">Q", b[2:10])[0] if len(b) > 9 else None), 10
            if size is not None and size > LARGEST:
                raise Closed()
            if size is not None and len(b) >= at + size:
                self.rest = b[at + size :]
                return b[0] & 15, b[at : at + size], bool(b[0] & 128)
            self._more()

    def send(self, thing):
        self._put(TEXT, json.dumps(thing).encode("utf-8"))

    def get(self):
        """The next event."""
        whole = b""
        while True:
            kind, data, last = self._frame()
            if kind == BYE:
                raise Closed()
            if kind == PING:
                self._put(PONG, data)
            elif kind != PONG:
                whole += data
                if len(whole) > LARGEST:
                    raise Closed()
                if last:
                    event = json.loads(whole)
                    return event if isinstance(event, dict) else {}

    def alive(self):
        """Answer what came while nobody asked. False when the other side has hung up meanwhile."""
        try:
            if not (self.rest or self.sock.pending() or select.select([self.sock], [], [], 0)[0]):
                return True
            usual = self.sock.gettimeout()
            self.sock.settimeout(0.02)
            try:
                while True:
                    kind, data, _ = self._frame()
                    if kind == BYE:
                        return False
                    if kind == PING:
                        self._put(PONG, data)
            except TimeoutError:
                return True  # that was all
            finally:
                self.sock.settimeout(usual)
        except (OSError, ValueError):
            return False

    def answers(self, seconds=1.0):
        """Whether the other side is still there. After the PC has slept, or in another network, a line can be dead without a sign."""
        mark = os.urandom(4)
        try:
            usual = self.sock.gettimeout()
            self._put(PING, mark)
            self.sock.settimeout(seconds)
            try:
                while True:
                    kind, data, _ = self._frame()
                    if kind == PONG and data == mark:
                        return True
                    if kind == BYE:
                        return False
                    if kind == PING:
                        self._put(PONG, data)
            finally:
                self.sock.settimeout(usual)
        except (OSError, ValueError):  # also when no answer came in time
            return False

    def close(self):
        try:
            self.sock.settimeout(0.5)
            self._put(BYE, struct.pack(">H", 1000))
        except (OSError, ValueError):
            pass
        self.sock.close()


class OpenLine(Kept):
    """`exchange` for the answers of a model (/responses) over the open line. Everything else, and every failure of that line, goes over HTTPS."""

    LIFE = 50 * 60  # seconds. The other side ends a line after an hour
    QUIET = 240  # seconds without a question, after which it is closed

    def __init__(self, connect=None, timeout=30, dial=Wire):
        super().__init__(connect)
        self.timeout, self.dial = timeout, dial
        self.wire, self.base, self.born = None, None, 0.0
        self.able = True  # this address has such a line
        self.hear = None  # is told the answer so far, whenever more of it has come
        self.end = None

    def open(self, base, headers=None):
        """Connect ahead of time. `headers`: with the key, without which only the normal way can be opened."""
        if not headers or not self.able:
            return super().open(base)
        try:
            with self.waking(), self.lock:
                wire, new = self._dial(base, headers)
                if not new and not wire.answers():
                    self.hang_up()
                    self._dial(base, headers)
        except (OSError, Refused):
            pass  # the question itself will report it
        finally:
            self._rest()

    def _dial(self, base, headers):
        """(line, True when it is new)"""
        if self.wire and self.base == base and time.monotonic() - self.born < self.LIFE and self.wire.alive():
            return self.wire, False
        self.hang_up()
        url = urlsplit(base)
        self.wire = self.dial(
            url.netloc, url.path + "/responses", {"User-Agent": "Freefall/1.0", **headers}, self.timeout
        )
        self.base, self.born = base, time.monotonic()
        return self.wire, True

    def hang_up(self):
        wire, self.wire = self.wire, None
        if wire:
            wire.close()

    def _rest(self):
        if self.end:
            self.end.cancel()
        self.end = threading.Timer(self.QUIET, self._quiet)
        self.end.daemon = True
        self.end.start()

    def _quiet(self):
        if self.lock.acquire(blocking=False):
            try:
                self.hang_up()
            finally:
                self.lock.release()

    def __call__(self, base, path, headers, body=None):
        if self.able and body is not None and path == "/responses":
            try:
                with self.lock:
                    return self._talk(base, headers, body)
            except Refused as no:  # a wrong key, or a server that is too busy, may be over the next time
                self.able = no.status in (301, 302, 303, 307, 308, 401, 403, 408, 429) or no.status >= 500
            except Closed:
                pass
            finally:
                self._rest()
        return super().__call__(base, path, headers, body)

    def _talk(self, base, headers, body):
        while True:
            try:
                wire, new = self._dial(base, headers)
            except OSError as problem:
                raise Closed() from problem  # the normal way tells what is wrong
            try:
                wire.send({**body, "type": "response.create"})
                return self._answer(wire)
            except TimeoutError as slow:
                self.hang_up()
                raise unreachable(slow) from None
            except (
                OSError,
                ValueError,
            ) as problem:  # it hung up while it was resting: then the question goes over a new line
                self.hang_up()
                if new:
                    raise Closed() from problem

    def _answer(self, wire):
        text, part = "", None
        while True:
            event = wire.get()
            kind = event.get("type")
            if kind == "response.output_text.delta":
                if event.get("output_index") != part:
                    text, part = text + "\n" if text else "", event.get("output_index")
                text += str(event.get("delta") or "")
                if self.hear:
                    self.hear(text)
            elif kind == "response.output_text.done" and text:
                if self.hear:
                    self.hear(
                        text + "\n"
                    )  # all of its lines are there. What is only bookkeeping follows up to a second later
            elif kind in ("response.completed", "response.incomplete"):
                return event.get("response") or {}
            elif kind in ("response.failed", "error"):
                self.hang_up()  # after an error the other side closes it as well
                raise self._problem(event)

    @staticmethod
    def _problem(event):
        error = event.get("error") or (event.get("response") or {}).get("error") or {}
        code, status = f"{error.get('code') or ''} {error.get('type') or ''}", event.get("status")
        if "websocket" in code:
            return Closed()  # it has lived for too long
        if type(status) is not int or status < 400:
            status = (
                429
                if re.search(r"rate|quota|too_many", code, re.I)
                else 404
                if re.search(r"not_?found", code, re.I)
                else 400
                if "invalid" in code
                else 500
            )
        return refusal(status, json.dumps({"error": error}).encode("utf-8"))
