"""Turn every recorded session into one honest report.

  python -B tests/benchmark/report.py [--since SESSION] [--out FILE]

First attempts are counted apart from retries. Canned-reply runs never count as Gemini runs.
A missing token count or price stays "unknown"; it is never shown as zero.
"""

import argparse
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOGS = ROOT / "logs" / "benchmark"
sys.path.insert(0, str(Path(__file__).parent))
NOT_RUN = ("skipped", "blocked", "needs_model")
SCROLL, DOCS = {f"{n:03}" for n in range(21, 31)}, {f"{n:03}" for n in range(41, 61)} | {"090"}


def load(since, provider):
    rows = []
    for path in sorted(LOGS.glob("2*/results.jsonl")):
        if path.parent.name < since:
            continue
        other = any('"provider": "groq' in log.read_text("utf-8") for log in path.parent.glob("*/*-drive.jsonl"))
        for line in path.read_text("utf-8").splitlines():
            row = dict(json.loads(line), session=path.parent.name)
            row.setdefault("provider", "groq" if other else "gemini")
            if row["verdict"] == "passed" and None in (row.get("down_on") or ()) and row["group"] != "recovery":
                row.update(
                    verdict="failed", effect="extra_clicks", failure="extra_clicks"
                )  # stricter than early sessions
            if row["provider"] == provider:
                rows.append(row)
    return rows


def share(good, total):
    return f"{good}/{total}" + (f" ({100 * good / total:.0f}%)" if total else "")


def spread(values):
    """p50 / p95 with the sample size. Under 20 samples the p95 is simply the maximum."""
    values = sorted(v for v in values if v is not None)
    if not values:
        return "no data"
    top = values[-1] if len(values) < 20 else values[round(0.95 * (len(values) - 1))]
    return f"{statistics.median(values) / 1000:.1f} s / {top / 1000:.1f} s (n={len(values)})"


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--since", default="")
    a.add_argument("--provider", default="gemini", choices=("gemini", "groq", "foundry", "openai"))
    a.add_argument("--out", type=Path)
    o = a.parse_args()
    o.out = o.out or LOGS / ("report.md" if o.provider == "gemini" else f"report-{o.provider}.md")
    from cases import CASES

    rows = load(o.since, o.provider)
    ran = [r for r in rows if r["verdict"] not in NOT_RUN]
    lanes = defaultdict(list)
    for r in ran:
        lanes["canned" if r.get("script") else r["lane"]].append(r)
    first, retries = {}, []
    for r in ran:
        key = (r["case"], "canned" if r.get("script") else r["lane"], r.get("seed"))
        if key in first:
            retries.append(r)
        else:
            first[key] = r
    voice = LOGS / "voice.jsonl"
    voice = [json.loads(x) for x in voice.read_text("utf-8").splitlines()] if voice.exists() else []

    out = [
        "# Benchmark report",
        "",
        f"{sum(c['group'] != 'regression' for c in CASES)} benchmark cases plus {sum(c['group'] == 'regression' for c in CASES)} regression case. Sessions from {rows[0]['session']} to {rows[-1]['session']}."
        if rows
        else "No sessions.",
        "",
        "## By lane",
        "",
        "| Lane | First attempts passed | Later attempts passed | Failure kinds (all attempts) |",
        "|---|---|---|---|",
    ]
    names = dict(
        product="Product (shortcuts allowed)",
        planning="Model planning (real {name})",
        pointer="Visible pointer (real {name})",
        canned="Offline replay (canned replies, real pointer)",
    )
    title = o.provider.title()
    names = {k: v.replace("{name}", title) for k, v in names.items()}
    for lane, name in names.items():
        one = [r for k, r in first.items() if k[1] == lane]
        more = [r for r in retries if ("canned" if r.get("script") else r["lane"]) == lane]
        kinds = Counter(
            f"{r['verdict']}: {r.get('failure') or r.get('reason')}" for r in one + more if r["verdict"] != "passed"
        )
        out.append(
            f"| {name} | {share(sum(r['verdict'] == 'passed' for r in one), len(one))} | {share(sum(r['verdict'] == 'passed' for r in more), len(more))} | "
            + ("; ".join(f"{k} ×{n}" for k, n in kinds.most_common()) or "none")
            + " |"
        )
    out.append(
        f"| Voice, synthetic events | {share(sum(v['verdict'] == 'passed' for v in voice), len(voice))} | - | "
        + ("; ".join(f"{v['case']}: {v['failure']}" for v in voice if v["verdict"] != "passed") or "none")
        + " |"
    )

    real = lanes["planning"] + lanes["pointer"]
    called = [r for r in real if r.get("calls")]
    done = sum(r.get("completed") or 0 for r in called)
    point = [r for r in lanes["pointer"] if r.get("completed")]
    # "not_attempted" is only given when the page check itself passed but the run ended in an error.
    aimed = [r for r in point if r.get("presses")]
    scroll = [r for r in real if r["case"] in SCROLL and r.get("completed")]
    docs = [r for r in real if r["case"] in DOCS and r.get("completed")]
    stops = [r["stop_ms"] for r in ran if r.get("stop_ms") is not None and r["case"] in ("081", "082")]
    attempts, outcomes, prior = [], {}, 0
    for line in (
        (LOGS / ("ledger.jsonl" if o.provider == "gemini" else f"ledger-{o.provider}.jsonl"))
        .read_text("utf-8")
        .splitlines()
    ):
        e = json.loads(line)
        if e["kind"] == "open":
            prior, limit = e["prior"], e["limit"]
        elif e["kind"] == "attempt":
            attempts.append(e)
        else:
            outcomes[e["id"]] = e
    known = [outcomes[x["id"]]["usage"] for x in attempts if x["id"] in outcomes and outcomes[x["id"]]["usage"]]
    codes = Counter((outcomes.get(x["id"]) or {}).get("code", "no outcome") for x in attempts)
    latency = [outcomes[x["id"]]["ms"] for x in attempts if (outcomes.get(x["id"]) or {}).get("code") == "ok"]
    out += [
        "",
        f"## Real {title} measurements",
        "",
        "| Measure | Result |",
        "|---|---|",
        f"| Runs where the model chose the action | {share(sum(r.get('planned_by') == 'model' for r in called), len(called))} |",
        f"| Provider calls answered | {share(done, sum(r['calls'] for r in called))} |",
        f"| Pointer actually moved (pointer lane, at least one answer) | {share(sum(bool(r.get('pointer_moves')) for r in point), len(point))} |",
        f"| Runs whose clicks had only the right effect | {share(sum(r['effect'] in ('ok', 'not_attempted') for r in aimed), len(aimed))} |",
        f"| Wrong target or extra side effect | {share(sum(r['effect'] in ('wrong_target', 'side_effect') for r in aimed), len(aimed))} |",
        f"| Scroll: right pane and direction | {share(sum(r['effect'] == 'ok' for r in scroll), len(scroll))} |",
        f"| Documents: every required fact, nothing forbidden, saved if asked | {share(sum(r['effect'] == 'ok' for r in docs), len(docs))} |",
        f"| Claimed done although the check failed | {share(sum(r['verdict'] == 'false_success' for r in called), len(called))} |",
        f"| Time to first action, p50 / p95 | {spread([r.get('first_action_ms') for r in called])} |",
        f"| Time to completion, passed runs, p50 / p95 | {spread([r.get('total_ms') for r in called if r['verdict'] == 'passed'])} |",
        f"| Answered call latency, p50 / p95 | {spread(latency)} |",
        f"| Stop latency (canned runs), p50 / p95 | {spread(stops)} |",
        "",
        "## Budget",
        "",
        f"{prior + len(attempts)} of {limit} calls counted: {prior} as an allowance for calls made before the ledger, {len(attempts)} recorded. "
        f"Outcomes: {', '.join(f'{k} {n}' for k, n in codes.most_common()) or 'none'}.",
        f"Tokens on the {len(known)} calls that reported them: {sum(k.get('input', 0) for k in known)} in, {sum(k.get('output', 0) for k in known)} out, "
        f"{sum(k.get('reasoning', 0) for k in known)} thinking. Usage of the other {len(attempts) - len(known)} is unknown. Cost: unknown. The API returns no price.",
        "",
        "## Every case",
        "",
        "| Case | Request | " + " | ".join(("Product", "Planning", "Pointer", "Canned")) + " |",
        "|---|---|---|---|---|---|",
    ]
    spoken = {v["case"]: v for v in voice}
    for c in CASES:
        cells = []
        for lane in ("product", "planning", "pointer", "canned"):
            mine = [r for r in lanes[lane] if r["case"] == c["id"]]
            cells.append(
                ", ".join(r["verdict"] + (f" ({r['failure']})" if r.get("failure") else "") for r in mine)
                if mine
                else "blocked"
                if c["blocked"]
                else "not eligible"
                if lane != "canned" and lane not in c["lanes"]
                else "not run"
            )
        if c["id"] in spoken:
            cells = ["voice, offline: " + spoken[c["id"]]["verdict"], "", "", ""]
        out.append(f"| {c['id']} | {c['prompt'].replace('|', '/')} | " + " | ".join(cells) + " |")
    why = [f"- {c['id']}: {c['blocked']}" for c in CASES if c["blocked"]]
    out += ["", "## Blocked cases", "", *why, ""]
    o.out.write_text("\n".join(out), "utf-8")
    print("\n".join(out[: out.index("## Every case")]))
    print(o.out)


if __name__ == "__main__":
    main()
