"""The real Freefall in the arcade: it is told “Play this for me”, sees the page, and has to find out by itself what to do. The game tells how it went, not Freefall.

  python -B tests/arcade/play.py [game ...] [words="Play this for me"] [goal=N] [seconds=N] [reflexes=no] [label=...] [-v]

It runs on the real screen with the real model, in a guest window of Edge. The windows of the person are hidden from Freefall, and a real click or key ends the run at once.
What it costs is added up in logs/benchmark/arcade-spent.json. When LIMIT is reached nothing is started any more.
"""

import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "benchmark")]
import talk  # noqa: E402
from arcade import GAMES, Hall  # noqa: E402

LOG, SPENT, LIMIT = talk.OUT / "arcade.jsonl", talk.OUT / "arcade-spent.json", 20.0
PRICE = dict(
    cached=0.0547, stored=1.3673, input=1.0938, output=5.4692
)  # euros for a million tokens of Terra, 25 December 2026


def euros(m):
    kept, new = m.get("cached", 0), m.get("stored", 0)
    return (
        kept * PRICE["cached"]
        + new * PRICE["stored"]
        + (m.get("input", 0) - kept - new) * PRICE["input"]
        + m.get("output", 0) * PRICE["output"]
    ) / 1e6


def spent(more=0.0):
    before = json.loads(SPENT.read_text("utf-8"))["euros"] if SPENT.exists() else 0.0
    if more:
        SPENT.write_text(json.dumps(dict(euros=round(before + more, 5))), "utf-8")
    return before + more


def spoken():
    """Seconds since the person's own Freefall did something. Who works by voice touches neither the mouse nor the keyboard."""
    return time.time() - max(
        (one.stat().st_mtime for one in (talk.ROOT / "logs" / "activity").glob("*.log")), default=0
    )


def main(names, words, more, seconds, reflexes, label, detail, url="", times=1):
    if spent() > LIMIT:
        sys.exit(f"{spent():.2f} euros are spent. Nothing was started.")
    if not talk.free(quiet=6, wait=20) or spoken() < 180:
        sys.exit("The desktop is in use. Nothing was started.")
    hall, place, t = Hall(), None, None
    try:
        place = talk.Place("about:blank", calls=60)
        os.environ["FFBENCH_HABITS"] = str(
            Path(place.folder.name) / "habits.json"
        )  # what the person has taught it stays out of this, and this out of that
        t = talk.Talk(place, show=(lambda *a, **k: print(*a, **k)) if detail else None)
        t.detail = detail
        t.d.s["reflexes"] = reflexes
        t.d.plan.agent.warm()  # as the app does it when it starts
        t.pump(4)  # and the task process loads what it needs while nobody speaks
        for name in names * times:
            t.meters = dict(calls=0)
            t.log.clear()
            hall.notes.clear()
            place.case(name)
            place.fresh(url or hall.url(name, **more))
            t.pump(12, lambda: url or hall.last(name, "open"))
            t.pump(0.6)
            t.d.plan.model.warm()  # what the app does as soon as somebody begins to speak or to write: the line to the model is open, and it has looked already
            t.d.prepare_host()
            t.pump(1.2)
            began = time.monotonic()
            t.d.plan.hear(words)
            t.pump(0.3)
            t.pump(seconds, lambda: t.settled())
            took = time.monotonic() - began
            if not t.settled():
                t.d.plan.halt()
                t.d.stop_task()
                t.pump(3, lambda: not t.d.task)
            t.pump(0.4)
            if url:  # a page that is not ours tells nobody how it went: then a picture of it does
                from PySide6.QtGui import QGuiApplication

                win = place.browser()
                l, u, r, b = win.rect if win else (0, 0, 1, 1)
                QGuiApplication.primaryScreen().grabWindow(0, l, u, r - l, b - u).save(
                    str(talk.OUT / f"page-{name}.png")
                )
            over, start = hall.last(name, "over") or {}, hall.last(name, "start")
            cost = euros(t.meters)
            total = spent(cost)
            orders = [one["text"] for one in t.log if one["kind"] == "orders"]
            told = [one["text"] for one in t.log if one["kind"] == "told"]
            did = [
                line
                for one in t.log
                if one["kind"] == "orders"
                for line in one["asked"].splitlines()
                if "fast " in line and (" clicks" in line or " click" in line or "broke off" in line)
            ]
            if detail:
                print("\n".join("      did " + line[:700] for line in did))
            row = dict(
                when=time.strftime("%Y-%m-%d %H:%M:%S"),
                label=label,
                game=name,
                words=words,
                reflexes=reflexes,
                score=over.get("score"),
                said=over.get("words", ""),
                good=bool(over.get("good")),
                played=over.get("seconds"),
                until_start=round(start["when"] - began, 2) if start else None,
                took=round(took, 1),
                questions=len(orders),
                euros=round(cost, 5),
                meters=dict(t.meters),
                told=told,
                orders=orders,
                did=did,
                notes=[{k: v for k, v in one.items() if k not in ("game", "when")} for one in hall.notes],
            )
            with open(LOG, "a", encoding="utf-8") as file:
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(
                f"{name:9} {'GOOD' if row['good'] else '-   '} {row['said'] or 'not finished':26} played {row['played'] or 0:6} s   began after {row['until_start']} s   all in {row['took']} s   {len(orders)} questions, {100 * cost:.2f} cent   told: {' | '.join(told)[-160:]}",
                flush=True,
            )
        print(f"spent so far: {spent():.3f} euros")
    except talk.Taken as why:
        print("ended:", why)
    finally:
        for over in (t and t.close, place and place.close):
            try:
                if over:
                    over()
            except (talk.Taken, OSError) as why:
                print("while closing:", why)


if __name__ == "__main__":
    args = sys.argv[1:]
    value = lambda name, other="": next((one.split("=", 1)[1] for one in args if one.startswith(name + "=")), other)
    main(
        [one for one in args if one in GAMES]
        or ([value("url").rstrip("/").rpartition("/")[2]] if value("url") else list(GAMES)),
        value("words", "Play this for me"),
        {key: value(key) for key in ("goal", "seed") if value(key)},
        float(value("seconds", "60")),
        value("reflexes", "yes") != "no",
        value("label"),
        "-v" in args,
        times=int(value("times", "1")),
        url=value("url"),
    )
