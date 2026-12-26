"""Codex is the agent. Its app server (open source, Apache 2.0) keeps the conversation and runs the loop: it asks the model, calls our tool with what the
model wants done, gives the result back, and goes on until it is over. Freefall is what it works with: the eyes, the hands and all their checks.

    the user's words ---> Agent.ask ---> turn/start ------> Codex ---> Bridge ---> the model that the user has chosen
    the task process <--- the lines <--- item/tool/call <-- Codex <--- its answer
    what they did, and the new screen -> the next Agent.ask, as the result of that call -> Codex ---> ...

The bridge is a small server on this PC. Codex knows no other one, so it needs no key and sends nothing anywhere by itself, and every provider that
Freefall knows works with it. It also translates: the model writes the short lines of listed.py ("click Save #5"), and Codex gets proper calls of a tool.
A call written out by the model takes a quarter of a second longer each time, and is no better.
Nothing of a conversation is written to the disk. When Codex is missing or does not answer, Freefall's own loop does the work.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from ffdrive import listed
from ffdrive.cloud import PROVIDERS, CloudError

from .common import ROOT

HOME = ROOT / "codex"  # its settings, written anew at each start, and the skills
SCREEN = "Screen:\n"  # what begins like this is over once there is a newer one
AROUND = "Good to know:\n"  # so is this: the time, and what is remembered about the user
LONG = 14000  # tokens of a conversation, without the guide. Then a new one begins: a long one is slow and costs more
IDLE = 20 * 60  # and after so many seconds without a word
TOOLS = [
    dict(
        type="function",
        name="pc",
        description="Works on the user's PC: carries out your lines, one after the other, and gives back what they did and the new screen.",
        inputSchema=dict(
            type="object",
            properties=dict(
                lines=dict(type="string", description="Lines from the list in your instructions, one below the other")
            ),
            required=["lines"],
            additionalProperties=False,
        ),
    )
]
SKILL = dict(
    type="function",
    name="skill",
    description="Gives you the instructions of a skill, to read before you begin with such a task.",
    inputSchema=dict(
        type="object", properties=dict(name=dict(type="string")), required=["name"], additionalProperties=False
    ),
)
CONFIG = """# Written by Freefall at each start. What you change here is lost.
model = "freefall"
model_provider = "freefall"
model_reasoning_effort = "none"
model_context_window = 400000
model_auto_compact_token_limit = 380000
approval_policy = "never"
sandbox_mode = "read-only"
web_search = "disabled"
check_for_update_on_startup = false
project_doc_max_bytes = 0
include_permissions_instructions = false
include_environment_context = false
include_apps_instructions = false

[analytics]
enabled = false

[history]
persistence = "none"

[skills]
include_instructions = false

[skills.bundled]
enabled = false

[features]
{off}

[model_providers.freefall]
name = "Freefall"
base_url = "http://127.0.0.1:9/v1"
wire_api = "responses"
env_key = "FREEFALL_BRIDGE"
request_max_retries = 0
stream_max_retries = 0
stream_idle_timeout_ms = 120000
"""
# Freefall has its own tools. What Codex brings for programmers would only make every question longer.
OFF = (
    "apps",
    "plugins",
    "remote_plugin",
    "multi_agent",
    "goals",
    "shell_tool",
    "unified_exec",
    "view_image",
    "image_generation",
    "browser_use",
    "computer_use",
    "in_app_browser",
    "hooks",
    "tool_suggest",
    "sleep_tool",
    "memories",
    "shell_snapshot",
)


class Lost(Exception):
    """Codex does not work here. The own loop takes over."""


def find(s=None):
    """The program of Codex on this PC: with Freefall, or as npm installs it. None when there is none."""
    node = Path(os.environ.get("APPDATA") or "") / "npm/node_modules/@openai/codex/node_modules/@openai"
    places = [
        Path(str((s or {}).get("codex_path") or "")),
        ROOT / "app/codex/codex.exe",
        *(
            node / f"codex-win32-{kind}/vendor/{name}-pc-windows-msvc/bin/codex.exe"
            for kind, name in (("x64", "x86_64"), ("arm64", "aarch64"))
        ),
    ]
    return next((one for one in places if one.suffix.lower() == ".exe" and one.is_file()), None)


def skills(folder=None):
    """{name: (what it is for, its file)}: each is a folder with a file SKILL.md, as Codex and others have them."""
    found = {}
    for file in sorted((folder or ROOT / "skills").glob("*/SKILL.md"))[:60]:
        try:
            head = re.match(r"\s*---\s*\n(.*?)\n---", file.read_text("utf-8-sig"), re.S)
        except (OSError, UnicodeError):
            continue
        told = dict(re.findall(r"(?m)^(name|description)\s*:\s*[\"']?(.+?)[\"']?\s*$", head[1])) if head else {}
        found[told.get("name", file.parent.name)[:60]] = " ".join(told.get("description", "").split())[:300], file
    return found


# ---- the way to the model


class Bridge(ThreadingHTTPServer):
    """What Codex takes for its model server. It listens on this PC only, and only to who knows the word that was made up for this run."""

    daemon_threads = True

    def __init__(self, think):
        self.think, self.word = think, secrets.token_urlsafe(24)
        super().__init__(("127.0.0.1", 0), Answer)
        threading.Thread(target=self.serve_forever, kwargs=dict(poll_interval=1), daemon=True).start()

    def handle_error(self, request, client_address):
        pass  # Codex hangs up when a question is broken off


class Answer(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def reply(self, status, kind, data):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.reply(200, "application/json", b'{"object": "list", "data": [], "models": []}')

    def do_POST(self):
        raw = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 64 * 1024 * 1024))
        if not secrets.compare_digest(
            self.headers.get("Authorization") or "", f"Bearer {self.server.word}"
        ) or not self.path.endswith("/responses"):
            return self.reply(403, "application/json", b'{"error": {"message": "not for you"}}')
        try:
            items, meters = self.server.think(json.loads(raw))
        except Exception as problem:  # its text is safe to show, and the agent has kept the real one
            return self.reply(
                400,
                "application/json",
                json.dumps(
                    {
                        "error": {
                            "message": str(problem) if isinstance(problem, CloudError) else "no answer",
                            "type": "invalid_request_error",
                            "code": "freefall",
                        }
                    }
                ).encode(),
            )
        number = "resp_" + secrets.token_hex(8)
        usage = dict(
            input_tokens=meters.get("input", 0),
            output_tokens=meters.get("output", 0),
            total_tokens=meters.get("input", 0) + meters.get("output", 0),
            input_tokens_details=dict(cached_tokens=meters.get("cached", 0)),
            output_tokens_details=dict(reasoning_tokens=meters.get("reasoning", 0)),
        )
        events = [dict(type="response.created", response=dict(id=number, status="in_progress", output=[]))]
        for n, item in enumerate(items):
            events += [
                dict(type="response.output_item.added", output_index=n, item=item),
                dict(type="response.output_item.done", output_index=n, item=item),
            ]
        events.append(
            dict(type="response.completed", response=dict(id=number, status="completed", output=items, usage=usage))
        )
        self.reply(
            200,
            "text/event-stream",
            "".join(f"event: {one['type']}\ndata: {json.dumps(one)}\n\n" for one in events).encode(),
        )


# ---- the app server


class Server:
    """`codex app-server`: one JSON message for each line, to it and from it."""

    def __init__(self, exe, bridge, heard):
        HOME.mkdir(exist_ok=True)
        shutil.rmtree(HOME / "tmp", ignore_errors=True)  # what the last runs have left there
        text, file = CONFIG.format(off="\n".join(f"{name} = false" for name in OFF)), HOME / "config.toml"
        if not file.is_file() or file.read_text("utf-8") != text:
            file.write_text(text, "utf-8")
        own = {
            key: value
            for key, value in os.environ.items()
            if not re.match(r"(?:OPENAI|CODEX|AZURE|ANTHROPIC)_", key, re.I)
        }
        self.p = subprocess.Popen(
            [
                str(exe),
                "app-server",
                "-c",
                f'model_providers.freefall.base_url="http://127.0.0.1:{bridge.server_port}/v1"',
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=str(HOME),
            creationflags=0x08000000,
            env=dict(
                own, CODEX_HOME=str(HOME), FREEFALL_BRIDGE=bridge.word, RUST_LOG="off", NO_PROXY="127.0.0.1,localhost"
            ),
        )
        from .service_group import ServiceGroup

        try:
            self.group = ServiceGroup(self.p)  # it ends with Freefall, also after a crash
        except OSError:
            self.group = None
        self.heard, self.cv, self.n, self.answers, self.gone = heard, threading.Condition(), 0, {}, False
        self.writing = threading.Lock()
        threading.Thread(target=self._read, daemon=True).start()
        self.call(
            "initialize",
            clientInfo=dict(name="freefall", title="Freefall", version="1.0"),
            capabilities=dict(experimentalApi=True),
        )
        self.send(method="initialized")

    def _read(self):
        try:
            for line in self.p.stdout:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if "method" in message:
                    self.heard(message)
                else:
                    with self.cv:
                        self.answers[message.get("id")] = message
                        self.cv.notify_all()
        except (OSError, ValueError):
            pass
        with self.cv:
            self.gone = True
            self.cv.notify_all()
        self.heard(None)

    def send(self, **message):
        try:
            with self.writing:
                self.p.stdin.write((json.dumps(message) + "\n").encode())
                self.p.stdin.flush()
        except (OSError, ValueError):
            raise Lost("it has ended") from None

    def call(self, method, timeout=15, **params):
        with self.cv:
            self.n += 1
            n = self.n
        self.send(id=n, method=method, params=params)
        with self.cv:
            self.cv.wait_for(lambda: n in self.answers or self.gone, timeout)
            answer = self.answers.pop(n, None)
        if not answer or "error" in answer:
            raise Lost(f"{method}: {str((answer or {}).get('error', 'no answer'))[:200]}")
        return answer.get("result") or {}

    def close(self):
        try:
            self.p.stdin.close()
        except OSError:
            pass
        if self.p.poll() is None:
            self.p.kill()
        if self.group:
            self.group.close()


# ---- the agent


def parts_of(item):
    """The texts in one entry of the conversation."""
    parts = item.get("output" if item.get("type") == "function_call_output" else "content")
    return (
        [parts]
        if isinstance(parts, str)
        else [str(part.get("text") or "") for part in parts or [] if part.get("type") in ("input_text", "output_text")]
    )


def conversation(items):
    """What Codex keeps, as the model gets it: [("user" or "assistant", text)] in turn. The calls are lines again. Of the screens, and of what is good to
    know, only the newest is left, and it stands at the end: the older ones cost time and money, and their numbers no longer count. What stands before the
    end never changes any more, so it is stored once and read again with every question."""
    out, newest = [], {}
    for item in items:
        kind, role = item.get("type"), item.get("role")
        if kind == "function_call":
            try:
                given = json.loads(item.get("arguments") or "{}")
            except ValueError:
                given = {}
            who, text = (
                "assistant",
                str(given.get("lines") or "") if item.get("name") == "pc" else f"skill: {given.get('name', '')}",
            )
        elif kind == "function_call_output" or kind == "message" and role == "user":
            who, texts = "user", []
            for text in parts_of(item):
                if mark := next((mark for mark in (AROUND, SCREEN) if text.startswith(mark)), ""):
                    newest[mark] = text
                else:
                    texts.append(text)
            text = "\n".join(texts)
            if text.startswith("<turn_aborted>"):
                text = "(The user broke in here. What was not reported as done was not done.)"
        else:
            continue  # the guide goes extra, and the last words of a task stand in its lines already
        if text and out and out[-1][0] == who:
            out[-1] = who, out[-1][1] + "\n" + text
        elif text:
            out.append((who, text))
    if now := "\n".join(newest[mark] for mark in (AROUND, SCREEN) if mark in newest):
        if out and out[-1][0] == "user":
            out[-1] = "user", out[-1][1] + "\n" + now
        else:
            out.append(("user", now))
    return out


class Agent:
    """One conversation with the model, over many tasks. `ask` stands where Freefall's own loop asked the model, and gives the same: lines to carry out."""

    def __init__(self, desk, model):
        self.d, self.model = desk, model
        self.cv = threading.Condition()
        self.turns = threading.Lock()  # one question at a time gets through to Codex
        self.server = self.bridge = None
        self.thread = self.turn = self.call = self.done = (
            None  # the conversation, what is going on in it, a call that waits for its result, the last turn that ended
        )
        self.said = ""  # the last message that was no call
        self.now = None  # the question that is being asked
        self.closing = None  # the last words of a turn that is over. The model is not asked for them
        self.size, self.used, self.wear = 0, 0.0, None
        self.broken = 0.0  # until when it is left alone after a failure

    # ---- whether it can, and getting ready
    def able(self):
        """Whether Codex is the agent right now."""
        return bool(
            self.d.s.get("agent", "codex") == "codex"
            and time.monotonic() > self.broken
            and self.d.s.get("cloud_provider") in PROVIDERS
            and find(self.d.s)
        )

    def warm(self):
        """Start it ahead of time, in the background."""

        def work():
            try:
                if self.able():
                    with self.turns:
                        self.ready()
            except (Lost, OSError):
                pass  # the question itself will notice

        threading.Thread(target=work, daemon=True).start()

    def ready(self):
        """A server that runs, and a conversation in it."""
        if not self.server or self.server.gone:
            self.forget()
            self.bridge = self.bridge or Bridge(self.think)
            self.server = Server(find(self.d.s), self.bridge, self.heard)
        wear = self.d.s.get("cloud_provider"), self.model.settings()[1], self.guide()
        if (
            self.thread
            and not self.turn
            and (wear != self.wear or self.size > LONG or time.monotonic() - self.used > IDLE)
        ):
            old, self.thread = self.thread, None
            try:
                self.server.call("thread/unsubscribe", 3, threadId=old)
            except Lost:
                pass
        if not self.thread:
            self.wear, self.size, self.used = wear, 0, time.monotonic()
            self.thread = self.server.call(
                "thread/start",
                model="freefall",
                modelProvider="freefall",
                baseInstructions=wear[2],
                dynamicTools=TOOLS + [SKILL] * bool(skills()),
                cwd=str(HOME),
                approvalPolicy="never",
                sandbox="read-only",
                ephemeral=True,
                environments=[],
            )["thread"]["id"]

    def guide(self):
        from .plan import quick

        known = skills()
        return (listed.quick(listed.TALK) if quick(self.d.s) else listed.TALK) + (
            "\n\nSkills are instructions for certain tasks. When one fits, reply only with this line first, and you get it:\nskill: NAME\nThere are:\n"
            + "\n".join(f"{name}: {what}" for name, (what, _) in known.items())
            if known
            else ""
        )

    def forget(self):
        self.thread = self.turn = self.call = self.done = self.closing = None

    def close(self):
        if self.server:
            self.server.close()
        if self.bridge:
            threading.Thread(target=self.bridge.shutdown, daemon=True).start()

    # ---- what Codex says
    def heard(self, message):
        with self.cv:
            if message is None:  # it has ended
                self.cv.notify_all()
                return
            method, told, number = message["method"], message.get("params") or {}, message.get("id")
            ours = told.get("threadId") == self.thread
            if method == "item/tool/call":
                if told.get("tool") == "skill":
                    threading.Thread(target=self.read_skill, args=(number, told.get("arguments")), daemon=True).start()
                elif ours:
                    self.call = (
                        number,
                        str((told.get("arguments") or {}).get("lines") or "")
                        if isinstance(told.get("arguments"), dict)
                        else "",
                    )
                    self.cv.notify_all()
            elif number is not None:  # a permission or a form: nothing of that kind belongs here
                threading.Thread(target=self.refuse, args=(number,), daemon=True).start()
            elif ours and method == "turn/started":
                self.turn = told["turn"]["id"]
            elif ours and method == "item/completed" and told["item"].get("type") == "agentMessage":
                self.said = str(told["item"].get("text") or "")
            elif ours and method == "turn/completed":
                self.done, self.turn, self.call = told["turn"], None, None
                self.cv.notify_all()

    def refuse(self, number):
        try:
            self.server.send(id=number, error=dict(code=-32601, message="not here"))
        except Lost:
            pass

    def read_skill(self, number, asked):
        found = skills().get(str((asked or {}).get("name") or "").strip())
        try:
            text = found[1].read_text("utf-8-sig")[:20000] if found else "There is no skill with this name."
            self.server.send(
                id=number, result=dict(success=bool(found), contentItems=[dict(type="inputText", text=text)])
            )
        except (OSError, UnicodeError, Lost):
            self.refuse(number)

    # ---- one question
    def ask(self, e, jpeg=None, part=None):
        """The next lines of the model. `e`: the question of the task process, with its parts: what the user said, what the last lines did, the screen."""
        now = SimpleNamespace(
            e=e,
            parts=e.get("parts") or {},
            jpeg=jpeg,
            part=part,
            effort=e.get("effort") or "none",
            usage={},
            error=None,
            over=False,
        )
        with self.cv:
            if self.now:
                self.now.over = True  # the user has spoken into the older one. Nobody waits for its answer any more
            self.now = now
            self.cv.notify_all()
        try:
            with self.turns:
                if now.over:
                    return "", {}
                self.ready()
                self.put(now)
                return self.answer(now)
        except (Lost, OSError) as problem:
            self.broken = time.monotonic() + 60
            self.d.log(f"Codex: {str(problem)[:160]}. Freefall goes on with its own loop.")
            server, self.server = self.server, None
            if server:
                server.close()
            raise Lost(str(problem)) from None
        finally:
            with self.cv:
                if self.now is now:
                    self.now = None

    def put(self, now):
        """Hand it over: as the result of the call that waits, or as something new that the user says."""
        parts, picture = now.parts, [dict(type="inputImage", imageUrl=url)] if (url := self.url(now.jpeg)) else []
        screen = SCREEN + str(parts.get("screen") or now.e.get("text") or "")
        words = "\n".join(f'The user says: "{one}"' for one in parts.get("words") or ())
        did = str(parts.get("did") or "")
        with self.cv:
            call, turn = self.call, self.turn
        self.said, self.done = "", None
        if call:
            if words:  # they speak while it works
                self.server.call(
                    "turn/steer", threadId=self.thread, expectedTurnId=turn, input=[dict(type="text", text=words)]
                )
            text = did or (
                "These lines were not carried out, because the user said something first."
                if words
                else "Nothing new to tell."
            )
            with self.cv:
                self.call = None
            self.server.send(
                id=call[0],
                result=dict(
                    success=True,
                    contentItems=[dict(type="inputText", text=text), dict(type="inputText", text=screen), *picture],
                ),
            )
            return
        if turn:
            self.interrupt()
        first = parts.get("first") or not self.used
        text = "\n".join(one for one in ((parts.get("said") if first else words or "Go on."), did) if one) or str(
            now.e.get("text") or ""
        )
        around = [dict(type="text", text=AROUND + parts["context"])] if first and parts.get("context") else []
        self.server.call(
            "turn/start",
            threadId=self.thread,
            effort="none",
            input=[
                dict(type="text", text=text),
                *around,
                dict(type="text", text=screen),
                *([dict(type="image", url=url)] if url else []),
            ],
        )

    @staticmethod
    def url(jpeg):
        import base64

        return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii") if jpeg else ""

    def answer(self, now, timeout=100):
        """Wait until Codex wants lines carried out, or the turn is over."""
        with self.cv:
            came = self.cv.wait_for(
                lambda: now.over or self.call or self.done or now.error or self.server.gone, timeout
            )
            self.used = time.monotonic()
            if now.over:
                return "", now.usage
            if now.error:
                self.cv.wait_for(lambda: self.done or self.server.gone, 3)
                raise now.error
            if self.call:
                return self.call[1], now.usage
            if self.done and self.done.get("status") == "completed":
                return "done: " + " ".join(self.said.split()), now.usage
            wrong = (self.done or {}).get("error") or {}
            raise Lost(
                "it did not answer"
                if not came
                else f"the turn is {(self.done or {}).get('status')}: {str(wrong.get('message') or '')[:120]}"
            )

    def interrupt(self):
        with self.cv:
            turn, thread = self.turn, self.thread
        if turn and thread:
            self.server.call("turn/interrupt", 5, threadId=thread, turnId=turn)
            with self.cv:
                self.cv.wait_for(lambda: not self.turn or self.server.gone, 5)
                self.done = None

    def think(self, body):
        """Codex wants an answer of the model. -> (its parts, what it used)"""
        with self.cv:
            now, last, self.closing = self.now, self.closing, None
        if last is not None:  # the task is over, and everybody knows how it ended
            return [self.message(last)], {}
        if not now:
            raise CloudError("Nobody asks.", "broken_off")
        if now.parts.get("first"):  # a second line to the model, for the case that the user speaks into this question
            spare = threading.Timer(0.2, self.model.warm, ("act",))
            spare.daemon = True
            spare.start()
        try:
            talk = conversation(body.get("input") or [])
            text, now.usage = self.model.ask(
                self.wear[2], talk[-1][1][:40000], "act", now.jpeg, now.effort, True, now.part, talk[:-1]
            )
            self.size = sum(len(said) for _, said in talk[:-1]) // 4
            skill = re.match(r"\s*(?:now:.*\n\s*)?skill\s*:\s*(\S.*?)\s*(?:\n|$)", text)
            name, given = ("skill", dict(name=skill[1])) if skill else ("pc", dict(lines=text))
            return [
                dict(
                    type="function_call",
                    id="fc_" + secrets.token_hex(8),
                    call_id="call_" + secrets.token_hex(8),
                    name=name,
                    status="completed",
                    arguments=json.dumps(given),
                )
            ], now.usage
        except CloudError as error:
            with self.cv:
                now.error = error
                self.cv.notify_all()
            raise

    @staticmethod
    def message(text):
        return dict(
            type="message",
            id="msg_" + secrets.token_hex(8),
            role="assistant",
            status="completed",
            content=[dict(type="output_text", text=text or "Done.", annotations=[])],
        )

    def over(self, outcome):
        """The task has ended. The conversation learns how, without another question to the model."""
        if not self.server or not (self.call or self.turn):
            return
        outcome = outcome or {}

        def work():
            with self.turns:
                try:
                    with self.cv:
                        call = self.call
                    if not call or outcome.get("status") == "stopped":
                        return self.interrupt()
                    told = str(outcome.get("summary") or "")
                    did = "\n".join("- " + line for line in outcome.get("last") or ())
                    how = {
                        "done": "The user has read your answer.",
                        "asked": "The user has read your question. What they say next answers it, or is something new.",
                    }.get(outcome.get("status"), f"It ended there. The user was told: {told[:300]}")
                    self.closing = told if outcome.get("status") in ("done", "asked") else "I could not finish that."
                    with self.cv:
                        self.call = self.done = None
                    self.server.send(
                        id=call[0],
                        result=dict(
                            success=True, contentItems=[dict(type="inputText", text=(did + "\n" if did else "") + how)]
                        ),
                    )
                    with self.cv:
                        self.cv.wait_for(lambda: self.done or self.server.gone, 5)
                    self.closing = None
                except Lost:
                    self.closing = None

        threading.Thread(target=work, daemon=True).start()
