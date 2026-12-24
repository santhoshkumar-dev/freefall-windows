# Freefall Windows implementation report

**This report describes the first Windows version of 20 December 2026.** Since then Freefall has become usable by voice alone:

- `ffdesk/continuous.py`, `ffdrive/local_ear.py`: listening all the time, speech recognised on this PC
- `ffdesk/plan.py`, `ffdrive/mind.py`: requests become steps that can be paused, corrected and continued
- `ffdrive/agent.py`, `ffdrive/listed.py`, `ffdrive/evidence.py`: work inside an app by the names of its controls, and the check of the result
- `ffdesk/reach.py`, `ffdrive/pointer.py`: numbers, grid, dragging, scrolling, held keys
- `ffdesk/dictation.py`, `ffdrive/dictate.py`: dictation and corrections
- `ffdesk/private.py`, `ffdrive/vault.py`: saved logins and signing in
- `ffdesk/setup.py`, `ffdesk/remember.py`, `ffdrive/memory.py`: set-up, settings, memory, own commands
- `ffdesk/watch.py`: starts Freefall again after a crash

See [HANDS-FREE.md](HANDS-FREE.md) and the newest part of [TEST-RESULTS.md](TEST-RESULTS.md).

20 December 2026 • Installed entry point [FreefallDesk.pyw](FreefallDesk.pyw) • [Original parity audit](PARITY.md) • [31 paired Windows screens](shots/integration-20261220-231214/index.html)

The existing Freefall Desk desktop shortcut starts the redesigned app. Ctrl+Alt+F toggles the panel. Drag the header to float or use the arrow to dock. Return submits. Hold Ctrl+Alt+Space for local speech. Esc clears drawings, double Esc interrupts input and Ctrl+Alt+X releases input and ends Drive. Settings → General reopens onboarding. Settings → Self-test sends a silent WAV to Whisper and checks the input desktop, capture API, exclusion and model health.

## Windows and Mac

[Light comparison](shots/integration-20261220-231214/mac-windows-light.png) · [Dark comparison](shots/integration-20261220-231214/mac-windows-dark.png) · [Windows overview](shots/integration-20261220-231214/index.png)

The Mac image is the upstream popover PNG scaled to 360 logical pixels. It predates parts of the current Swift source. Windows images are Qt renders with synthetic task data. No desktop screenshots are included. Regenerate light and dark pairs with the installed Python 3.15 and `FreefallDesk.pyw --shot`. Each run creates a timestamped directory. The HTML index and reference comparisons are separate review artifacts.

Phase | Implemented | Remaining differences and limits
---|---|---
2 | [Theme](ffdesk/theme.py), day/dusk colors, type, dimensions, motion, live appearance, DWM requests and solid fallback | Windows fonts, effects, GPU composition and glyphs differ. Weak text colors are adjusted for contrast.
3 | [Popover](ffdesk/popover.py), tray anchor, floating, model state, View / Background / Drive, voice, answer, questions, confirmations, steps, Recent, Stop, Settings and History | View combines read-only answers and written guidance. No separate Mac Dry-run, Guide or continuous Live mode. Stop also appears in footer. Typed or spoken replies retain the visible task and continue via a new host request with the question and answer, not a persistent Mac session. Log files are per request. Answers have Copy and Dismiss, no direct Insert.
4 | [Buddy and ink](ffdesk/overlay.py), flight handshake, cursor follow, state labels, Drive Stop pill, arrows, numbered steps, boxes, notes and answers. Click or Esc clears marks. | Real-time mic amplitude, full annotation anchoring, rich answer scrolling, card editing and Mac-specific effects are incomplete. Drive uses the existing brain drawing grammar. View shows a written answer. The confirmation is in the popover, not attached to the target. No physical mixed-DPI or multi-monitor verification.
5 | [Five steps, practice, settings, diagnostics and history](ffdesk/pages.py), local models, privacy scope, startup, microphone link, allow Drive, speech shortcut, pace, safety countdown and local timeline | Repeated sky art is simplified. Practice is an embedded directory, without the full FixtureApp menu/dialog catalog. Shortcut recorder supports Ctrl+Alt plus a letter or Space. History uses available JSONL clocks, lacks six fully separated Mac stages and dry-run replay. No cloud accounts, downloads, cloud speech, password entry or ability to disable mandatory approvals. Self-test checks input readiness. Real injection is tested separately.
6 | [UI Automation](ffdrive/uia.py), [private capture, frame gate and keyboard layout](ffdrive/parity.py), [Drive dispatch](ffdrive/host.py), [grounding](ffdrive/ground.py) and [router](ffdrive/router.py) | Numbered tables are supplied to the bundled planner only in one-app Drive. Desktop Drive stays coordinate-based. Background retains the bundled Windows client and a new Qt approval window. Private mode binds one visible HWND and PID with process creation time. Apps that cannot render through PrintWindow can fail closed. Private Drive blocks global shortcuts, drag, hold and opening another app. UIA cannot identify every custom-drawn or inaccessible web field. No assurance of complete masking for all apps. Non-US layouts, actual focus/value insertion through UIA and full planner use of element commands still need broader testing.

## Measured checks

- Theme 7/7, Desk 6/6 and engine 5/5. The contrast minimum was 4.988:1 over 64 pairs. Tests live in tools/theme_test.py, tools/desk_test.py and tools/parity_test.py. Run the engine suite with app/brain/python/python.exe -I -B. The installed app can find the existing PySide6 package even when absent from the shell's default import path.
- [Input](logs/integration-fixtures-20261220-230534/input_selftest.txt) passed 16/16 in 8.91 s. Double Esc interrupted typing after 60/200 characters. [Stale](logs/integration-fixtures-20261220-230534/stale_test.txt) passed both assertions in 17.62 s. The first click was rejected after the window moved, one replacement click landed at (349, 190). [Repeat](logs/integration-fixtures-20261220-230534/repeat_click_test.txt) delivered one click in 7.58 s and refused the second when the verifier was unavailable. Prior baseline delivered two.
- The isolated Qt fixture exposed the Search button and Query field. The password rectangle was detected and excluded from the table. UIA Invoke emitted the fixture's Search signal. On this PC, private Notepad capture took 111 ms for a 1920×1080 frame. Four numbered table builds took 65.5, 65.3, 65.0 and 64.5 ms with 25 rows. This measures construction cost. There is no matched end-to-end planner speedup measurement.
- A 2.9 s local two-flight test recorded 182 Qt paints, 62.8/s, median 16.0 ms and 95th percentile 16.7 ms. This is not a GPU presentation trace. Measurements preceded final glyph/label adjustments.
- Live integration used the redesigned entry widget, real manual setup and Drive consent, Fast model and existing router. Host times exclude startup, consent and between-task delays. Self-test passed the default input desktop and window affinity checks, capture 0.12 s, model health 0.04 s and Whisper silent WAV 1.17 s. Live tests ran once. Later visual and input-guard refinements were checked with non-input tests. Actual microphone speech, Background operation and an end-to-end private planner run were not verified.

Task | Phase 2 baseline | Integration | Evidence
---|---:|---:|---
[Notepad](logs/runs/20261220-230733-24128-drive.jsonl) | 2.026 s | 1.497 s | Text read back. Test line differed between runs.
[Clair de Lune](logs/runs/20261220-230737-12796-drive.jsonl) | 11.668 s | 12.481 s | Tab title matched. Actual audio unverified.
[Switch to Notepad](logs/runs/20261220-230751-17636-drive.jsonl) | 0.112 s | 0.114 s | Foreground verified.

All three requests used direct routing. Differences cannot be attributed to element tables. The installed shortcut was subsequently launched. Both visible surfaces returned WDA 0x11, llama health returned OK and the three listeners on 8080, 8178 and 8765 were bound to 127.0.0.1. Models, packages and the bundled brain on disk were left unchanged. No new model instructions were authored. Run logs can contain personal data. The new Desk forces strict focus checks, Background confirmations and transcript review.

## Rollback

Quit Freefall from the tray. In PowerShell from the Freefall folder run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Restore-PrePort.ps1`. The script backs up current files, restores the Phase 1 corrected Desk, prior settings, approval and changed engine files, and keeps a local import-path fallback. It does not remove the new modules or run logs, undo browser activity or discard Notepad documents. If you enabled Windows login startup, turn it off in Settings first. The script was syntax checked, not run against the active installation. FreefallDesk.classic.pyw is the corrected pre-redesign source. FreefallDesk.before-mac-ui.pyw is the older original with the history collision.

## Cloud inference

See [setup and rollback](CLOUD-SETUP.md), [providers](CLOUD-PROVIDERS.md) and [privacy](PRIVACY.md). The portable source now lives under FreefallLocal\freefall-fork\windows-local.
