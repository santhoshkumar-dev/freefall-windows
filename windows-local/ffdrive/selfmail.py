"""Self-addressed plain text from a standalone Gmail composer only."""

import os
import re
import time
from urllib.parse import urlsplit, parse_qs
from . import winutil as wu, media, uia


def inspect_draft(win, subject):
    url = media.address(win) or ""
    u = urlsplit(url)
    if u.scheme != "https" or u.netloc != "mail.google.com" or not re.fullmatch(r"/mail/u/\d+/", u.path):
        return
    fields = parse_qs(u.query)
    if (
        set(fields) - {"fs", "to", "su", "body", "tf", "view"}
        or fields.get("fs") != ["1"]
        or fields.get("su") != [subject]
    ):
        return
    values = {}

    def visit(e, el):
        if e["layer"] == "document" and e["role"] == "AXTextField":
            values.setdefault(e["title"], []).append(uia.prop(el, 30045))

    entries = uia.inspect(win, table=True, documents=True, visit=visit, timeout=2)[1]
    doc = [e for e in entries if e["layer"] == "document"]
    if not doc or doc[0]["role"] != "AXTextArea":
        return
    account = re.fullmatch(r"Compose Mail - ([\w.+-]+@gmail\.com) - Gmail", doc[0]["title"], re.I)
    if not account or fields.get("to") != [account[1]]:
        return
    body = fields.get("body", [""])[0]
    if (
        not body
        or len(body) > 150
        or not body.isprintable()
        or values != {"Subject": [subject], "Message Body": [body]}
    ):
        return
    texts = [e["title"] for e in doc if e["role"] == "AXStaticText"]
    if (
        len(texts) != 3
        or texts[0] != subject
        or texts[2] != body
        or not re.fullmatch(r"[^@]*\(" + re.escape(account[1]) + r"\)", texts[1])
    ):
        return
    buttons = [
        e
        for e in doc
        if e["role"] == "AXButton"
        and e["enabled"]
        and re.fullmatch(r"Send \(Ctrl-Enter\)", e["title"].replace("\u202a", "").replace("\u202c", ""))
    ]
    if len(buttons) == 1:
        return account[1], body, buttons[0], url


def send(plan, ctl, emit, ui_pid):
    def fail(reason):
        return dict(status="unverified", summary=reason)

    wins = [
        w for w in wu.windows_of("msedge.exe") if w.title.startswith("Compose Mail - ") and not wu.protected_reason(w)
    ]
    if not wins and not ctl.stop.is_set():
        candidates = []
        for win in wu.windows_of("msedge.exe"):
            if wu.protected_reason(win) or wu.AUTH_TITLE.search(win.title):
                continue
            for e in uia.inspect(win, table=True, documents=True, timeout=2)[1]:
                if e["role"] == "AXTab" and not e["layer"] and e["title"].startswith("Compose Mail - "):
                    candidates.append((win, e))
        if len(candidates) == 1:
            win, tab = candidates[0]

            def select(e, el):
                if not uia.same(tab, e):
                    return False
                pattern = uia.interface(el, 16, (uia.I,), 10010)
                if pattern:
                    try:
                        if (
                            not ctl.stop.is_set()
                            and wu.user32.GetForegroundWindow() == win.hwnd
                            and wu.input_desktop().lower() == "default"
                        ):
                            uia.call(pattern, 3)
                            return True
                    finally:
                        uia.release(pattern)
                return False

            if wu.focus(win.hwnd) and uia.inspect(win, table=True, documents=True, visit=select)[2]:
                for _ in range(15):
                    current = wu.info(win.hwnd)
                    if current and current.title.startswith("Compose Mail - "):
                        wins = [current]
                        break
                    time.sleep(0.1)
    if len(wins) != 1 or ctl.stop.is_set() or not wu.focus(wins[0].hwnd):
        return fail("Open one standalone Gmail compose window.")
    w = wins[0]

    def safe():
        return (
            not ctl.stop.is_set()
            and wu.input_desktop().lower() == "default"
            and wu.user32.GetForegroundWindow() == w.hwnd
        )

    draft = inspect_draft(w, plan.text)
    if not draft or not safe():
        return fail("Could not verify a plain text draft addressed only to yourself.")
    account, body, button, url = draft
    approved = ctl.auto_verified
    if approved:
        emit("verify", method="Auto: exact self-addressed Gmail draft")
    else:
        cid = os.urandom(12).hex()
        ctl.confirm_pid = ui_pid
        try:
            emit(
                "confirm",
                id=cid,
                app="Gmail",
                summary=f"Send to {account}\n{plan.text}\n{body}",
                reason="Send this message once?",
            )
            approved = ctl.wait_answer(cid, 60)
        finally:
            ctl.confirm_pid = None
    if not approved or ctl.stop.is_set():
        return dict(status="stopped", summary="Send not approved. Nothing sent.")
    time.sleep(0.35)
    if not safe() or inspect_draft(w, plan.text) != draft:
        return fail("Draft or foreground changed. Nothing sent.")

    def guard():
        return safe() and media.address(w) == url and safe()

    # Use the same document scoping when looking up the approved button again.
    if uia.perform(w, button, "el_press", "", guard, documents=True) != "ok":
        return fail("Could not invoke Send safely. Check Sent before retrying.")
    emit("action", line="invoke approved Gmail Send", status="ok")
    for _ in range(20):
        if not safe():
            break
        items = uia.inspect(w, table=True, documents=True)[1]
        if any(
            e["layer"] == "document" and e["title"].strip() in ("Message sent", "Your message has been sent.")
            for e in items
        ):
            return dict(status="done", summary="Gmail confirmed the message was sent.")
        time.sleep(0.2)
    return fail("Send invoked once. Check Sent for delivery. No retry.")
