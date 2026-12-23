# Freefall benchmark

100 cases in four lanes that share the same pages, seeds and reset state. `manifest.json` lists them.

| Lane | What it proves | Gemini calls |
|---|---|---|
| `product` | The shipped app, Windows shortcuts allowed | Only when no shortcut fits |
| `planning` | Gemini picks the action, any input method | Yes |
| `pointer` | Gemini picks a point and the real mouse goes there | Yes |
| `pointer --script` | Canned replies through the real window, guards and mouse. Says nothing about Gemini | None |

Voice cases 091 to 100 run in `voice_offline.py` with synthetic events: no microphone and no network.

## Run it

Run from the install folder. `python` is the desktop Python 3.15 that has PySide6.

```powershell
python -B tests/benchmark/run.py --lane pointer --script
python -B tests/benchmark/run.py --lane product
python -B tests/benchmark/run.py --lane pointer --cases 012 --budget 4
python -B tests/benchmark/voice_offline.py
python -B tests/benchmark/report.py
```

`--budget` is the most Gemini calls the session may make. It is 0 unless given. `--seed 500` moves every layout. `--repeat 1` marks a retry.
The runner waits until nobody has touched the PC for 10 seconds, and stops the batch if someone does. Keep the mouse still while it runs.

Free checks: `app/brain/python/python.exe -B tests/benchmark/test_offline.py` and `python -B tests/benchmark/test_ui.py`.
`probe.py text` spends one counted call and prints Google's exact quota error.

## Rules it keeps

- Each call is written to `logs/benchmark/ledger.jsonl` before it is sent. A missing or damaged ledger, or a used-up budget, means no call. Create one with `--init-ledger PRIOR`.
- A separate guest Edge profile, public pages and synthetic text only. Other windows are refused.
- The planner never sees selectors, coordinates or expected answers. The page records trusted input events, and those are what is scored.
- Benchmark mode exists only while `FFBENCH_CONFIG` is set. Normal launches have no test filter or counter.
