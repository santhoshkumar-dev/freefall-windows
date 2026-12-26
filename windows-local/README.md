# Freefall Local for Windows

Freefall listens to you, looks at your screen, does what you ask on your PC,
checks whether it worked and writes the answer on the screen. It can be set up
and used with your voice alone.

One model gets your own words together with a picture of the window in front and
decides what they mean. There are no rules for single websites. A few commands
that mean the same everywhere, such as "stop", "scroll down" or "volume up",
need no model. What you say while it works changes what it does next.
It can write and draw over every app, and does longer research over several
pages. With Foundry and OpenAI the model may also use its own computer tool;
every action goes through the same checks.
[HANDS-FREE.md](HANDS-FREE.md) has everything you can say,
[PRIVACY.md](PRIVACY.md) says what leaves the PC, and
[TEST-RESULTS.md](TEST-RESULTS.md) says what works and what does not yet.

This source snapshot contains the window and voice (ffdesk), what works on the
screen (ffdrive), a speech server for PCs without a speech model (server), and
the gateway of the paid plan (server/gate). The Python brain of the upstream
Windows client is a runtime dependency of this port.

Use an existing Freefall installation to run the source. Keep the runtime
directories beside FreefallDesk.pyw, and install PySide6 in the desktop Python
environment. The Windows Freefall client and its Python brain are expected under
app/, and the voice detection under whisper/ (tools/setup_vad.py). The speech
model is fetched with tools/get_languages.py. Start FreefallDesk.pyw with
pythonw.exe, or Start.bat.

The code is formatted with `ruff format` (ruff.toml).

The fork contains source only. Runtime binaries, model weights, local settings,
captured audio, screenshots and live run logs are excluded.

## Benchmark

See [tests/benchmark/README.md](tests/benchmark/README.md) for the cases and how to run them, and
[ARCHITECTURE-AUDIT.md](ARCHITECTURE-AUDIT.md) for the design review.
