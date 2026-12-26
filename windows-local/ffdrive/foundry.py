"""Temporary testing: Microsoft Foundry, signed in with an existing project's .env file.

The file is named by `foundry_env` in desk-settings.json. It is read when a request is made.
Nothing from it is copied, shown or logged except the endpoint and the deployment name.
"""

from __future__ import annotations

import json
import re
import time
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

SETTINGS = Path(__file__).resolve().parents[1] / "desk-settings.json"
SCOPE = "https://cognitiveservices.azure.com/.default"
NAMES = {
    "tenant": "AZURE_TENANT_ID",
    "client": "AZURE_CLIENT_ID",
    "secret": "AZURE_CLIENT_SECRET",
    "endpoint": "AZURE_OPENAI_ENDPOINT",
    "model": "AZURE_OPENAI_DEPLOYMENT_LUNA",
}
_token = {"value": None, "until": 0.0, "file": None}


def env_path():
    try:
        value = json.loads(SETTINGS.read_text("utf-8-sig")).get("foundry_env")
    except (OSError, ValueError, AttributeError):
        value = None
    return Path(value) if isinstance(value, str) and value else None


def _gone(why):
    """What the user hears. `why` is for whoever sets it up again: it names what is missing, never a value."""
    from .cloud import NO_ACCESS, CloudError

    return CloudError(NO_ACCESS, "no_key", detail=why)


def config(path=None):
    """The five settings, or a CloudError."""
    path = Path(path) if path else env_path()
    if not path:
        raise _gone("Choose the .env file that holds the Foundry settings.")
    try:
        text = path.read_text("utf-8-sig")
    except (OSError, UnicodeError):
        raise _gone("The Foundry .env file could not be read.") from None
    found = dict(re.findall(r"(?m)^[ \t]*(?:export[ \t]+)?(\w+)[ \t]*=[ \t]*(.*?)[ \t]*$", text))
    values = {key: found.get(name, "").strip("\"'") for key, name in NAMES.items()}
    missing = [NAMES[key] for key, value in values.items() if not value]
    if missing:
        raise _gone("The Foundry .env file is missing " + ", ".join(missing) + ".")
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", values["tenant"]):
        raise _gone("AZURE_TENANT_ID is not a tenant ID.")
    values["base"] = values["endpoint"].rstrip("/") + "/openai/v1"
    return values


def forget():
    """The token was refused: the next question signs in again."""
    _token["value"] = None


def renew():
    """Sign in anew some minutes before it has to be, so that nobody waits for that while they want something. The old token counts until then."""
    if _token["value"] and time.monotonic() > _token["until"] - 900:
        token(_token["file"], anew=True)


def token(path=None, anew=False):
    """A short-lived access token, kept in this process's memory only."""
    from .cloud import CloudConnectionError, CloudError, NoRedirect

    path = Path(path) if path else env_path()
    if _token["value"] and _token["file"] == path and time.monotonic() < _token["until"] and not anew:
        return _token["value"]
    values = config(path)
    form = urlencode(
        {
            "client_id": values["client"],
            "client_secret": values["secret"],
            "scope": SCOPE,
            "grant_type": "client_credentials",
        }
    ).encode()
    request = Request(
        f"https://login.microsoftonline.com/{values['tenant']}/oauth2/v2.0/token",
        form,
        {"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "Freefall/1.0"},
    )
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=15) as reply:
            result = json.loads(reply.read(65536))
        value, life = result["access_token"], int(result.get("expires_in", 600))
    except HTTPError as problem:
        if problem.code == 429 or problem.code >= 500:
            raise CloudError("The Microsoft sign-in is too busy at the moment.", "overloaded", problem.code) from None
        if problem.code < 400:
            raise CloudError("The Microsoft sign-in was sent somewhere else.", "bad_json") from None
        raise _gone("Microsoft sign-in failed. Check the Foundry .env file.") from None
    except (ValueError, KeyError, TypeError):  # a hotel's Wi-Fi answers with a page of its own
        raise CloudError("The Microsoft sign-in did not answer as expected.", "bad_json") from None
    except (OSError, HTTPException):
        raise CloudConnectionError("There is no internet at the moment.", "network") from None
    _token.update(value=value, until=time.monotonic() + max(60, life - 300), file=path)
    return value
