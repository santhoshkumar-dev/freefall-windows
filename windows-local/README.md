# Freefall Local for Windows

Freefall listens to you, does what you ask on your PC, checks whether it worked
and tells you. It can be set up and used with your voice alone.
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
files named in the launcher under models/. The optional whisper-vulkan/
runtime enables GPU transcription. The launcher falls back to Whisper Base
when Turbo fails to start or exits. Launch FreefallDesk.pyw with pythonw.exe.

The fork contains source only. Runtime binaries, model weights, local settings,
captured audio, screenshots and live run logs are excluded.

## Benchmark

See [tests/benchmark/README.md](tests/benchmark/README.md) for the cases and how to run them, and
[ARCHITECTURE-AUDIT.md](ARCHITECTURE-AUDIT.md) for the design review.
