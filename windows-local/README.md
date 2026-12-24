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

This source snapshot contains the Windows tray panel, local services launcher,
desktop automation engine and hands-free speech client. The upstream Windows
client and Python brain are runtime dependencies of this port.

Use an existing Freefall Local installation to run the source. Keep the runtime
directories beside FreefallDesk.pyw and install PySide6 in the desktop Python
environment. PanelHost.ps1 expects the Windows Freefall client and its Python
brain under app/, llama.cpp under llama/, Whisper under whisper/ and the model
files named in the launcher under models/. Hands-free listening uses Qwen3-ASR on
this PC: a llama.cpp build with Vulkan under llama/, and Qwen3-ASR-1.7B-Q8_0.gguf
and mmproj-Qwen3-ASR-1.7B-BF16.gguf from ggml-org/Qwen3-ASR-1.7B-GGUF under models/. The optional whisper-vulkan/
runtime enables GPU transcription. The launcher falls back to Whisper Base
when Turbo fails to start or exits. Launch FreefallDesk.pyw with pythonw.exe.

The fork contains source only. Runtime binaries, model weights, local settings,
captured audio, screenshots and live run logs are excluded.

## Benchmark

See [tests/benchmark/README.md](tests/benchmark/README.md) for the cases and how to run them, and
[ARCHITECTURE-AUDIT.md](ARCHITECTURE-AUDIT.md) for the design review.
