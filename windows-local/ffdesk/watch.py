"""Starts Freefall and starts it again when it crashes or hangs. A person without hands cannot do that.

The app reports every few seconds that it lives, and what it is doing, on its standard output. That text stays in memory
and goes to the next start, so Freefall can say what was interrupted. It never repeats it by itself.
"""

import os
import subprocess
import sys
import threading
import time
import traceback

QUIT, AGAIN = 0, 77  # how the app ends: closed by the user, or to be started again
BEAT = 5.0  # seconds between two signs of life
MISSED = 9  # that many in a row are a hang. Counting them, a PC that slept is none
TRIES, WITHIN = 5, 300.0  # more crashes than this in so many seconds: the next tries come slowly
LONG = 300.0  # so many seconds apart. It never gives up: nobody else may be there to start Freefall
WAS = "FREEFALL_WAS"


def keep(command, beat=BEAT, missed=MISSED, pause=1.0):
    """Run `command` until it ends as wanted. Gives its last exit code."""
    crashes, was, lived = [], None, False
    while True:
        env = {k: v for k, v in os.environ.items() if k != WAS}
        if was is not None:
            env[WAS] = was
        app = subprocess.Popen(
            command, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env
        )
        state = dict(news=False, begun=False, doing="")

        def listen(pipe=app.stdout, state=state):
            with pipe:
                for line in pipe:
                    state.update(news=True, begun=True)
                    if line.startswith(b"doing "):
                        state["doing"] = line[6:].decode("utf-8", "replace").strip()

        threading.Thread(target=listen, daemon=True).start()
        silent = 0
        while True:
            try:
                code = app.wait(beat)
                break
            except subprocess.TimeoutExpired:
                silent = 0 if state["news"] or not state["begun"] else silent + 1
                state["news"] = False
                if silent >= missed:
                    app.kill()
        try:
            from .cursors import undress

            undress(always=True)  # it may have ended while the pointer had its look
        except (OSError, ImportError, AttributeError):
            pass
        if code == QUIT:
            return code
        was = state["doing"] if code != AGAIN else None
        if code != AGAIN:
            now = time.monotonic()
            crashes = [at for at in crashes if now - at < WITHIN] + [now]
            lived = lived or state["begun"]
            if not lived:
                return code  # it has never even started
            time.sleep(LONG if len(crashes) > TRIES else pause * len(crashes))


def record(problem, file=None):
    """What went wrong inside, for a developer: kind and places in the code, never a value or a text of the user."""
    from pathlib import Path

    file = Path(file or Path(__file__).resolve().parents[1] / "logs" / "problems.log")
    places = [f"{Path(f.filename).name}:{f.lineno}" for f in traceback.extract_tb(problem.__traceback__)[-6:]]
    try:
        file.parent.mkdir(exist_ok=True)
        old = file.read_text("utf-8").splitlines()[-200:] if file.exists() else []
        file.write_text(
            "\n".join([*old, f"{time.strftime('%Y-%m-%d %H:%M:%S')} {type(problem).__name__} {' > '.join(places)}"])
            + "\n",
            "utf-8",
        )
    except (OSError, ValueError):
        pass


def tell(line):
    """From the app to its watcher, if there is one."""
    if "--watched" in sys.argv:
        try:
            os.write(1, (" ".join(line.split())[:200] + "\n").encode("utf-8"))
        except OSError:
            pass
