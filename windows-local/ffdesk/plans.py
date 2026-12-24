"""Who thinks for Freefall: the paid plan, a key of the user's own, or a model on this PC. Only what is behind it, without windows: brain.py shows it.

The paid plan is not on sale yet. It shows only with the switch FREEFALL_PAID_PLAN=1, see `flag`, so a build without it has just the other two.
"""
import json
import os
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from ffdrive.cloud import PROVIDERS, RECOMMENDED, CloudError, at_home, credential, endpoint, valid_model

ROOT = Path(__file__).resolve().parents[1]
FLAGS = ROOT / "freefall.env"           # never part of the source, see freefall.env.example
PLANS = ("paid", "key", "local")
BEHIND = "foundry"                      # what the paid plan runs on
FIRST = ("openai", "anthropic", "gemini", "openrouter", "xai", "mistral", "deepseek", "groq", "azure")      # what most people have
HOMES = (("Ollama", 11434), ("LM Studio", 1234), ("llama.cpp", 8080), ("Jan", 1337), ("KoboldCpp", 5001), ("GPT4All", 4891), ("vLLM", 8000))


def flag(name):
    """A switch for whoever builds or tests Freefall: from the environment, or a line NAME=1 in freefall.env beside the program."""
    value = os.environ.get(name)
    if value is None:
        try:
            lines = FLAGS.read_text("utf-8-sig").splitlines()
        except OSError:
            lines = []
        value = next((line.partition("=")[2] for line in lines if line.partition("=")[0].strip() == name), "")
    return value.strip().strip("\"'").lower() in ("1", "true", "yes", "on")


def paid():
    return flag("FREEFALL_PAID_PLAN")


def offered():
    return [plan for plan in PLANS if plan != "paid" or paid()]


def chosen(s):
    """The plan of these settings, also of those from before there were plans."""
    plan = s.get("plan") or ("local" if s.get("cloud_provider") == "local" else "paid" if s.get("cloud_provider") == BEHIND else "key")
    return plan if plan in offered() else "key"


# ---- the ones to choose from

def named(s, code):
    """What people call it."""
    own = (s.get("custom_providers") or {}).get(code)
    return own["name"] if own else PROVIDERS[code].name if code in PROVIDERS else "your AI"


def providers(s):
    """[(code, name)] for a key of one's own: the usual ones first, then the rest by name, then those that the user has added."""
    hidden = {"custom", "local", BEHIND}
    rest = sorted((code for code in PROVIDERS if code not in FIRST and code not in hidden), key=lambda code: PROVIDERS[code].name.lower())
    behind = [(BEHIND, "Microsoft Foundry (settings file)")] if s.get("foundry_env") or s.get("cloud_provider") == BEHIND else []
    return [(code, PROVIDERS[code].name) for code in (*FIRST, *rest)] + behind + [(code, own["name"]) for code, own in (s.get("custom_providers") or {}).items()]


def add(s, name, base):
    """A provider of the user's own. -> its code. The address is checked first."""
    known = dict(s.get("custom_providers") or {})
    code = next(f"custom-{n}" for n in range(1, 1000) if f"custom-{n}" not in known)
    known[code] = dict(name=" ".join(name.split())[:40] or "My provider")
    base = endpoint(code, base)
    s["custom_providers"] = known
    s["cloud_endpoints"] = {**s.get("cloud_endpoints", {}), code: base}
    return code


def drop(s, code):
    """Forget one that the user has added, with its key."""
    try:
        credential(code, address(s, code), "remove")
    except (CloudError, OSError):
        pass
    for key in ("custom_providers", "cloud_endpoints", "cloud_models"):
        s[key] = {name: value for name, value in (s.get(key) or {}).items() if name != code}


def address(s, code):
    return endpoint(code, (s.get("cloud_endpoints") or {}).get(code, ""))


def model(s, code):
    return (s.get("cloud_models") or {}).get(code) or RECOMMENDED.get(code, "")


def keyed(s, code):
    """Whether there is a key for it on this PC, or it needs none."""
    try:
        return bool(credential(code, address(s, code)))
    except (CloudError, OSError, KeyError):
        return False


def ready(s, code):
    """Whether tasks could go there right now."""
    return bool(code in PROVIDERS and valid_model(model(s, code)) and keyed(s, code))


def why_not(s, plan, code):
    """What is still missing, in a sentence. "" when nothing is."""
    if plan == "paid":
        return "" if ready(s, BEHIND) else "The Freefall plan is not open yet. Please choose another way for now."
    if plan == "local":
        return "" if ready(s, "local") else "Choose a model first." if (s.get("cloud_endpoints") or {}).get("local") else "No model server was found on this PC."
    return "" if ready(s, code) else "Choose a model first." if keyed(s, code) else f"{named(s, code)} still needs your key."


# ---- a model on this PC

def servers(found=HOMES):
    """The model servers that run on this PC: [(name, address, [model])]. Only this PC is asked."""
    opener = build_opener(ProxyHandler({}))

    def look(home):
        name, port = home
        try:
            with socket.create_connection(("127.0.0.1", port), .3):
                pass
            base = f"http://127.0.0.1:{port}/v1"
            with opener.open(base + "/models", timeout=3) as reply:
                rows = json.loads(reply.read(500000)).get("data") or []
            models = [one["id"] for one in rows if isinstance(one, dict) and valid_model(one.get("id")) and not re.search(r"embed|rerank|whisper|tts", one["id"], re.I)]
            return name, base, models
        except (OSError, ValueError, AttributeError):
            return None
    with ThreadPoolExecutor(len(found)) as pool:
        return [one for one in pool.map(look, found) if one]


def likely(models):
    """The one of these that most likely sees pictures. The eye test tells for sure."""
    return max(models, key=lambda name: (bool(re.search(r"vl|vision|llava|gemma-?[34]|pixtral|minicpm-?v|mistral-small3|llama4|omni|ui-", name, re.I)), -len(name)), default="")


# ---- to use one

def what_goes(s, code):
    """What leaves this PC with it, in plain words."""
    if code == "local" or at_home(re.sub(r"^\w+://|[:/].*$", "", (s.get("cloud_endpoints") or {}).get(code, ""))):
        return "Everything stays at home: your words and pictures of the window in front go only to the model on your own PC or network."
    return f"For each task your words, the names of what is on the screen and, when needed, a picture of the window in front go to {'Freefall' if code == BEHIND and paid() else named(s, code)}. " + (
        "Passwords are left out." if code == BEHIND and paid() else "Passwords are left out. They may charge you for it.")


def use(d, plan, code):
    """From now on this one gets the tasks. Called only after the user has seen `what_goes` and agreed."""
    s, code = d.s, {"paid": BEHIND, "local": "local"}.get(plan, code)
    s.update(plan=plan, cloud_mode="Cloud", cloud_provider=code, cloud_models={**s.get("cloud_models", {}), code: model(s, code)}, private=False, redact_typing=False, allow_drive=True, benchmark_planner=False,
             gemini_auto_drive=True, gemini_auto_voice=True, gemini_continuous=True, local_voice=True)
    s[code + "_direct_tasks"] = True
    d.listener.provider = code              # the ear on this PC stays the same
    d.save()
    d.mode_changed()


# ---- what the eye test found

def sight(s, code):
    """How this model sees: "pixels", "norm1000" or "none". "" when nobody has tested it yet."""
    return (s.get("sight") or {}).get(f"{code}|{model(s, code)}", "")


def seen(s, code, way):
    s["sight"] = {**(s.get("sight") or {}), f"{code}|{model(s, code)}": way}
