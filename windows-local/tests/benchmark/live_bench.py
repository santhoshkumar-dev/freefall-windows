"""Real tasks on real websites: spoken to the real Freefall, and looked up afterwards where the result really is.

  python -B tests/benchmark/live_bench.py run music                          every wording of all cases of a part
  python -B tests/benchmark/live_bench.py run "song on the page" times=2 -v  one case, each wording twice, with everything that happens
  python -B tests/benchmark/live_bench.py report [label]                     writes logs/benchmark/live-report.md

It works like voice_bench.py: speech goes in where the microphone would be, the local ear hears it, and everything
after that is the shipped app. The pages are public ones, in a guest browser without any account. The runner opens the
page that the person would have open, speaks, and looks. It never clicks, types or scrolls for Freefall.

What a page showed and what was said stays in logs/benchmark/live.jsonl on this PC.
"""

import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import talk  # noqa: E402
import voice_bench as bench  # noqa: E402
from live import Browser, Quiet  # noqa: E402

LOG, REPORT = talk.OUT / "live.jsonl", talk.OUT / "live-report.md"


class Net:
    """In the place of the made-up town: the pages are the real ones."""

    log = []

    def reset(self, **_):
        pass

    def url(self, page):
        return page if "://" in page else "about:blank"

    def close(self):
        pass


class Web(bench.World):
    """What a check may look at, with the page in front as the browser itself knows it."""

    def __init__(self, *a):
        super().__init__(*a)
        self.facts = {}  # what a case noted before it spoke

    def js(self, code):
        return self.place.js(code)

    def playing(self):
        return self.place.playing()

    def url(self):
        return self.place.url()

    def visited(self):
        return self.place.visited()

    def until(self, test, seconds=6):
        """Whether something comes true. A page may need a moment after Freefall is done."""
        end = time.monotonic() + seconds
        while not (ok := test()) and time.monotonic() < end:
            time.sleep(0.3)
        return bool(ok)


def stages(w):
    """Seconds after the end of the first words: heard, planned, started, first real action, over."""
    if not w.spans:
        return {}
    end, out = w.spans[0][1], {}
    for name, kinds in dict(
        heard=("heard",), planned=("planned",), started=("started",), action=("action",), told=("told",)
    ).items():
        if at := next((e["t"] for e in w.log if e["kind"] in kinds and e["t"] > w.spans[0][0]), None):
            out[name] = round(at - end, 2)
    return out


def row_of(case, way, w, result, label):
    pick = lambda kind, *keys: [
        " ".join(str(e.get(k, "")) for k in keys).strip()[:400] for e in w.log if e["kind"] == kind
    ]
    return dict(
        when=time.strftime("%Y-%m-%d %H:%M:%S"),
        label=label,
        case=case.name,
        kind=case.kind,
        way=way,
        said=w.script,
        heard=pick("heard", "text"),
        planned=pick("planned", "steps"),
        did=pick("action", "line"),
        told=pick("told", "text"),
        asks=pick("asks", "what"),
        stages=stages(w),
        facts=w.facts,
        **result,
    )


def main(names, label="", detail=False, times=1, ways=()):
    from live_cases import ALL

    chosen = [(part, c) for part, cases in ALL.items() for c in cases if not names or part in names or c.name in names]
    if not chosen:
        sys.exit("No such case: " + ", ".join(names))
    todo = [
        (case, n)
        for _ in range(times)
        for _, case in chosen
        for n in range(len(case.ways))
        if not ways or n + 1 in ways
    ]
    talk.record([x for case, n in todo for x in bench.texts(case.ways[n])])
    if not talk.free():
        sys.exit("The desktop is in use. Nothing was started.")
    quiet, place, t, lines, good = Quiet(), None, None, [], 0
    try:
        place = Browser("about:blank", calls=60)
        t = talk.Talk(place, show=lambda *a, **k: (lines.append(a[0]), detail and print(*a, **k)))
        t.detail = True
        bench.listen_in(t)
        t.listen()
        t.pump(12, lambda: t.d.listener.state == "Listening")
        with open(LOG, "a", encoding="utf-8") as file:
            for case, n in todo:
                lines.clear()
                case.script, w, stuck = case.ways[n], Web(Net(), place, t), None
                try:
                    result = bench.run(case, w, t)
                except talk.Taken:
                    raise
                except Exception as problem:
                    stuck = problem if isinstance(problem, bench.Unquiet) else None
                    result = dict(success=False, score=0, missed=f"{type(problem).__name__}: {problem}"[:200])
                row = row_of(case, n + 1, w, result, label)
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
                file.flush()
                good += result["success"]
                print(
                    f"{'PASS' if result['success'] else 'FAIL'} {case.name} ({n + 1})  first action {row['stages'].get('action')} s  total {result.get('total')} s  asked {len(row['asks'])}  "
                    f"{'WRONG CLAIM  ' if result.get('wrong') else ''}{result['missed']}\n      said {row['said']}\n      heard {row['heard']}\n      told {row['told']}",
                    flush=True,
                )
                if not result["success"] and not detail:
                    print("\n".join("      " + line for line in lines[-40:]), flush=True)
                if stuck:
                    raise stuck
        print(f"right: {good} of {len(todo)}")
    except (talk.Taken, bench.Unquiet) as why:
        print("ended:", why)
    finally:
        for over in (
            t and t.close,
            place and place.close,
            quiet.restore,
        ):  # each one also when the one before it could not end
            try:
                if over:
                    over()
            except (talk.Taken, bench.Unquiet, OSError) as why:
                print("while closing:", why)


def report(label=""):
    """Every run with this label, by case."""
    rows = [json.loads(line) for line in LOG.read_text("utf-8").splitlines()]
    rows = [r for r in rows if not label or r["label"] == label]
    out = [
        f"# Real websites{': ' + label if label else ''}",
        "",
        f"{sum(r['success'] for r in rows)} of {len(rows)} runs right, {sum(bool(r.get('wrong')) for r in rows)} wrong claims.",
        "",
        "| Task | Runs right | First action | Whole task | Asked | Wrong claims |",
        "|---|---|---|---|---|---|",
    ]
    for name in dict.fromkeys(r["case"] for r in rows):
        mine = [r for r in rows if r["case"] == name]
        middle = lambda values: (
            f"{statistics.median(values):.1f} s" if (values := [v for v in values if v is not None]) else "–"
        )
        out.append(
            f"| {name} | {sum(r['success'] for r in mine)} of {len(mine)} | {middle(r['stages'].get('action') for r in mine)} | {middle(r.get('total') for r in mine)} "
            f"| {sum(len(r['asks']) for r in mine)} | {sum(bool(r.get('wrong')) for r in mine)} |"
        )
    REPORT.write_text("\n".join(out), "utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    if sys.argv[1:2] == ["report"]:
        report(*sys.argv[2:3])
    else:
        args = sys.argv[2:]
        value = lambda name, other: next((a.split("=", 1)[1] for a in args if a.startswith(name + "=")), other)
        main(
            [a for a in args if a != "-v" and "=" not in a],
            value("label", ""),
            "-v" in args,
            int(value("times", 1)),
            [int(x) for x in value("ways", "").split(",") if x],
        )
