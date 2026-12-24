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

Free checks: `app/brain/python/python.exe -B tests/benchmark/test_offline.py` and `python -B tests/benchmark/test_setup.py`.
`probe.py text` spends one counted call and prints Google's exact quota error.

## Rules it keeps

- Each call is written to `logs/benchmark/ledger.jsonl` before it is sent. A missing or damaged ledger, or a used-up budget, means no call. Create one with `--init-ledger PRIOR`.
- A separate guest Edge profile, public pages and synthetic text only. Other windows are refused.
- The planner never sees selectors, coordinates or expected answers. The page records trusted input events, and those are what is scored.
- Benchmark mode exists only while `FFBENCH_CONFIG` is set. Normal launches have no test filter or counter.

## Voice benchmark

`voice_bench.py` speaks each case to the real Freefall and checks what came out of it. The apps are our own: `town.py` serves lists, a calendar, mail, a chat, a shop, notes, settings and a form on this PC only. All names, prices and passwords in it are invented.

```powershell
python -B tests/benchmark/voice_bench.py run trouble           # a part: spoken, everyday, long, trouble, hands
python -B tests/benchmark/voice_bench.py run "silent save" -v  # single cases by name
python -B tests/benchmark/voice_bench.py report
python -B tests/benchmark/test_town.py                         # without a desktop, about 50 seconds
```

| Part | What it asks |
|---|---|
| `trouble` | Pages and programs that misbehave: a question in the way, a late or silent save, a refusal, a page that lies, a dead shop, a program that hangs, a name that is taken |
| `hands` | What somebody meets who does everything by voice: silence after a question, a long note, a file into a folder, a setting, a form with an error, a dialog that blocks, no internet, no microphone |

- **The end counts.** `check` looks at the data of the town, the files or the log of the test program, never at what Freefall says. `how` checks the way there, like "asked first".
- **Wrong claims are counted apart.** `claimed` means that Freefall left the person believing it was done; `wrong` means that it was not. A wrong claim is never a success. `goal` is set where a good end is not the same as "done", as in a form that refuses. The words that take a "done" back are a list in `voice_bench.py` (`DENIES`): look at the sentence itself before you trust a single result.
- **No case reaches the next.** Before the pages are new, a running task is stopped, then ended if it does not listen; an open question is never answered with a yes. If Freefall does not become quiet, the run ends.
- **Nothing of the user is touched.** Files are made in the temporary folder of the run. No internet, no microphone and a locked PC are stand-ins inside the test.

A fault is switched on with `start=dict(fault=dict(late=5))`. The top of `town.py` lists all of them. `stuck_app.py` has the programs that hang, ask before closing, open with a message, or push to the front.
The pages `signin`, `password`, `code`, `change` and `framed` are for signing in by voice. They never store what was typed, only whether it was right and how long it was.
