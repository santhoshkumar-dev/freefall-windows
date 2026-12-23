"""Cloud Drive end-to-end replay with synthetic Windows frames and Gemini responses."""
from __future__ import annotations

import asyncio
import sys
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import offline_drive as fixture
from ffdrive import cloud_drive, host
from ffdrive.cloud import CloudError


def verify_privacy():
    window = SimpleNamespace(exe="explorer.exe", rect=(0, 0, 500, 300))
    frame = SimpleNamespace(jpeg=b"synthetic JPEG", meta={})
    assert cloud_drive.screen_for_provider(frame, {"explorer.exe"}, window, lambda *a: True) == frame.jpeg
    for apps, current, masks in [
        ({"notepad.exe"}, True, []),
        ({"explorer.exe"}, False, []),
        ({"explorer.exe"}, True, [(10, 10, 20, 20)]),
    ]:
        frame.meta["masks"] = masks
        try:
            cloud_drive.screen_for_provider(frame, apps, window, lambda *a: current)
        except CloudError:
            continue
        raise AssertionError("Shadowed, stale or protected observation was accepted.")
    frame.meta = {"entries": [{"title": "Payment card number"}]}
    try:
        cloud_drive.screen_for_provider(frame, {"explorer.exe"}, window, lambda *a: True)
    except CloudError:
        pass
    else:
        raise AssertionError("Sensitive accessibility text was accepted for cloud capture.")
    assert "fixture-secret" not in cloud_drive.safe_context("Password: fixture-secret")


async def run():
    calls = []
    original = host.run_drive

    def generate(client, model, system, text, *, jpeg):
        assert client.provider == "gemini" and model == "gemini-helium"
        assert jpeg.startswith(b"\xff\xd8")
        assert "untrusted" in system and "Quarry" in text
        calls.append(text)
        return ('press #1' if len(calls) <= 2 else 'done "The Quarry folder is open."'), {"input": 120, "output": 12}

    async def cloud(args, cfg, control):
        args.cloud_provider, args.cloud_model = "gemini", "gemini-helium"
        args.cloud_endpoint, args.cloud_apps = "", {"explorer.exe"}
        args.benchmark_planner = True
        return await original(args, cfg, control)

    with ExitStack() as stack:
        stack.enter_context(patch.object(host, "run_drive", cloud))
        stack.enter_context(patch.object(cloud_drive.Client, "generate", generate))
        await fixture.replay("ui-mate-9b", "Quarry", False)
    assert len(calls) >= 2, "The request did not exercise multiple model turns."


if __name__ == "__main__":
    verify_privacy()
    asyncio.run(asyncio.wait_for(run(), timeout=30))
    print("Cloud Drive passed using mocked Gemini planning and real guarded replay logic.")
