# The gateway of the Freefall plans

A customer with a plan has no key of their own. Their Freefall sends its questions and their voice here, with the key that their PC got when it was connected to their account.
The gateway puts our keys in place of it, passes everything on, counts what it cost, and takes that from their credits.

| What | Where |
| --- | --- |
| Accounts, credits, plans, promo codes, Razorpay | the office, another server: `/api/freefall` there |
| Our keys for the AI (Fireworks) and for speech (Sarvam) | only here, in `.env` |
| The key of a PC | in Windows on that PC. The office knows only its fingerprint |

**Nothing is kept or logged of what is said, seen or answered.** The log has only what went wrong, and never about whom.

## What it does with credits

- One credit is worth 10 paise of what the services charge: 0.49 rupees for a minute of speech, 0.15 / 0.003 / 0.60 dollars for a million tokens that are read, read again from the
  store, and written (2026-12-26). When a price changes, change it in `gate.py` and in `ffdrive/office.py`.
- What was used is told to the office every 20 seconds, each report under its own number, so that it counts once. While the office does not answer, the reports wait.
- When the last credit is gone, 50 more can be used. That is enough to buy some by voice for somebody who cannot use their hands. The next credits pay them back.
- An account that is set to “unlimited” in the admin panel is only counted.
- The line to the speech service is open only while somebody talks and for 20 seconds after that. It allows only some lines at a time, and most PCs are silent most of the day.

## Setting it up

1. A name that leads to the server, such as `gate.example.com`, straight and without a proxy in front of it: a proxy took 360 to 900 ms instead of 46.
2. Copy this folder to the server, for example to `/opt/freefall-gate`, and `gate.env.example` to `.env`. Fill it in.
3. `docker compose up -d --build`. `https://gate.example.com/health` says “well”.
4. In the Freefall that customers get, `freefall.env` has `FREEFALL_PAID_PLAN=1`, `FREEFALL_OFFICE=` and `FREEFALL_GATE=` with the two addresses.

To try all of it on one PC: `GATE_OFFICE=http://localhost:3000` and the other three variables, then `python gate.py`, and `http://localhost:3000` and `http://localhost:8091` as the
two addresses. Razorpay has test keys that move no money.

The tests are in `tests/benchmark/test_gate.py`. They need `aiohttp` and use stand-ins for everything that costs something.
