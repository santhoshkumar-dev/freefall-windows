"""Resolve explicitly requested recency in a verified, active local directory."""

from dataclasses import dataclass
from pathlib import Path
import os
import re

from .intent import ordered, locations


@dataclass(frozen=True)
class FileTarget:
    name: str
    modified: int
    folder: str


def draft_request(text):
    # Only a local draft. Never infer a recipient, mail client or delivery action.
    return re.fullmatch(
        r"(?:please )?(?:find(?: and open)?|open|show) (?:the )?"
        r"(latest|newest|most recent|(?:first|second|third) most recent) (?:pdf )?invoice"
        r"(?:[ ,]+(?:and |then |and then )?open it)?"
        r"(?:[ ,]+(?:and |then |and then )?(?:read|extract|get|check) (?:its |the )?(?:total|amount)(?: due)?)?"
        r"[ ,]+(?:and |then |and then )?(?:(?:prepare|create|write|make) (?:an? )?(?:email )?draft|draft (?:an? )?email)"
        r"(?: (?:with|including) (?:its |the )?(?:amount|total))?[.!?]*",
        text.strip(),
        re.I,
    )


def request(text):
    if draft := draft_request(text):
        return draft
    return re.fullmatch(
        r"(?:open|show|find and open) (?:the )?(?:(first|second|third) most recent|latest|newest|most recent)(?: (pdf|file|one|document))?[.!?]*",
        text.strip(),
        re.I,
    )


def choose(text, files, folder):
    m = request(text)
    if not m:
        return None
    if draft_request(text):
        files = [
            f
            for f in files
            if re.search(r"(?i)(?:^|[^a-z])invoice(?:[^a-z]|$)", Path(f["name"]).stem)
            and Path(f["name"]).suffix.lower() in (".pdf", ".txt", ".docx", ".odt", ".rtf")
        ]
        m = request("open " + m[1] + (" pdf" if "pdf invoice" in text.lower() else " document"))
    rank = {"first": 1, "second": 2, "third": 3}.get((m[1] or "").lower(), 1)
    kind = (m[2] or "").lower()
    if kind == "document":
        files = [f for f in files if Path(f["name"]).suffix.lower() in (".pdf", ".txt", ".docx", ".odt", ".rtf")]
    item = ordered(files, ".pdf" if kind == "pdf" else "", rank)
    if item and Path(item["name"]).suffix.lower() in (
        ".pdf",
        ".txt",
        ".docx",
        ".odt",
        ".rtf",
        ".png",
        ".jpg",
        ".jpeg",
        ".csv",
    ):
        return FileTarget(item["name"], item["modified"], folder)


def current_folder(rows):
    paths = locations(rows)
    if len(paths) != 1:
        return None
    value = next(iter(paths))
    if not re.match(r"^[a-z]:\\", value):
        import winreg

        known = {
            "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
            "documents": "Personal",
            "desktop": "Desktop",
            "pictures": "My Pictures",
        }
        if value not in known:
            return None
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        ) as k:
            value = os.path.expandvars(winreg.QueryValueEx(k, known[value])[0])
    if re.match(r"^[a-z]:\\", value, re.I):
        import ctypes

        if ctypes.windll.kernel32.GetDriveTypeW(value[:3]) == 3 and not Path(value).is_junction():
            return value


def resolve(text, rows):
    try:
        folder = current_folder(rows)
        if not folder:
            return None
        files = []
        with os.scandir(folder) as entries:
            for i, e in enumerate(entries):
                if i > 4000:
                    return None
                if e.is_file(follow_symlinks=False) and not e.stat(follow_symlinks=False).st_file_attributes & 0x400:
                    files.append(dict(name=e.name, modified=e.stat(follow_symlinks=False).st_mtime_ns))
        return choose(text, files, folder)
    except OSError:
        return None


def still_ranked(text, target):
    return unchanged(target) and resolve(text, [{"location": target.folder}]) == target


def unchanged(target):
    try:
        stat = (Path(target.folder) / target.name).lstat()
        return stat.st_mtime_ns == target.modified and not stat.st_file_attributes & 0x400
    except OSError:
        return False


def draft(goal, target, rows):
    """Build an unsent, recipient-free message in RAM, then verify its wire form."""
    from email.message import EmailMessage
    from email.parser import BytesParser
    from email.policy import default

    docs = [r for r in rows if r.get("kind") == 50030 and matches(target, r["title"])]
    if len(docs) != 1 or not docs[0].get("runtime"):
        return None
    parts = [
        r["title"]
        for r in rows
        if r.get("kind") == 50020
        and not r.get("protected")
        and any(n[2] == docs[0]["runtime"] for n in r.get("path", ()))
    ]
    if not goal.remember_amount(target.name, " ".join(parts)):
        return None
    _, currency, amount = goal.facts["amount"]
    body = f"The invoice total is {currency} {amount}."
    message = EmailMessage()
    message["Subject"] = "Invoice amount"
    message["X-Unsent"] = "1"
    message.set_content(body)
    checked = BytesParser(policy=default).parsebytes(message.as_bytes())
    if (
        checked.defects
        or checked["X-Unsent"] != "1"
        or any(k in checked for k in ("To", "Cc", "Bcc"))
        or checked.get_content().strip() != body
        or not goal.draft_matches(target.name, body, False)
    ):
        return None
    return f"Subject: {checked['Subject']}\n\n{body}"


def matches(target, title):
    return bool(target and re.search(r"(?:^|[/\\])" + re.escape(target.name) + r"(?:$| - | — | – )", title, re.I))


def row_for(target, refs):
    hits = [
        (n, e)
        for n, e in refs.items()
        if e.get("enabled") and e.get("kind") in (50007, 50029) and e["title"].casefold() == target.name.casefold()
    ]
    return hits[0] if len(hits) == 1 else None
