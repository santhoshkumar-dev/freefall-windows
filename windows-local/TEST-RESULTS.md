# Astra Windows build

## Hands-free update, Silero 6.2.0

The active detector now uses ffdesk/silero.py and the CPU library in whisper/Release. No Whisper weights or server flags changed. The basic detector is retained on missing, invalid or failed Silero initialization. A runtime failure clears the pending utterance before falling back. The panel log identifies the active detector. No voice samples are persisted by the detector. This update supersedes the earlier hands-free results below.

The installed ggml-silero-v6.2.0.bin is 885098 bytes, SHA-256 2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987. On another installation use the explicit setup command to fetch only this file from the [pinned ggml-org repository](https://huggingface.co/ggml-org/whisper-vad/tree/9ffd54a1e1ee413ddf265af9913beaf518d1639b). Ordinary startup never downloads it.

~~~powershell
& .\app\brain\python\python.exe -I -B tools\setup_vad.py
& .\app\brain\python\python.exe -I -B tools\offline_vad.py --whisper
& .\app\brain\python\python.exe -I -B tools\offline_vad.py --variable --whisper
~~~

The replay feeds identical synthetic 16 kHz audio into the production session with mocked devices and UI. Three consecutive 32 ms windows above the onset threshold start listening. A lower threshold retains speech and the 1.5 s end pause is unchanged. The existing pre-roll is kept. The Whisper option uses isolated temporary loopback inference on the actual end-of-speech buffers.

|Condition across fixed and varied runs|Basic starts with completed audio|Silero starts with completed audio|Final transcript matches|
|---|---:|---:|---:|
|Normal|8/8|8/8|8/8|
|Quiet, RMS 300 with elevated initial noise estimate|0/8|8/8|8/8|
|Added synthetic fan|8/8|8/8|8/8|

Four phrases across two synthesis runs and three conditions are not 24 independent speakers. No false interruption or submission on silence, hiss, fan, synthetic key bursts, tone or synthesized chords. A one-second pause retained both clauses. Simulated task interruption occurred 200 to 300 ms after clip onset. Typical CPU processing was about 0.5 ms per 100 ms audio block. Raw Whisper still confused Stop and top. Initial end-to-end results were 11/12. On a short ambiguous result the existing Base cancellation check now filters low-frequency rumble from the original PCM. It can only confirm cancellation or discard the ambiguity. The two final runs passed 12/12 each including this fallback. Fan Stop recognition took 1052 and 869 ms, independent of the earlier interruption. Missing and corrupt weights, repeated start/stop and a simulated processing error were also checked. Policy replay passed 113/113. Live microphone quality, background conversations, speech mixed with music, device choice and speaker accents remain unverified.

## Reproduction and scope

Use the installed runtime, with the three profiles in profiles.json. Start FreefallDesk.pyw with Desktop Python and PySide6. Local inference uses the existing Vulkan llama.cpp server with one slot, 8192 context and 1024 pixel image edge. The Windows UI-Mate adapter uses computer_use XML or structured calls, a 0–999 grid, at most two distinct full frames and 1024 output tokens. It requests thinking off and never executes generated code. Smart and Fast keep Freefall's norm1000 grammar. Explicit choices survive the one-time migration. A fallback is reported separately from the preferred profile.

Run from the installation in PowerShell. The first two commands simulate a desktop. The last two require installed model assets and start temporary loopback servers. Neither needs a live microphone, input or the normal UI.

~~~powershell
& .\app\brain\python\python.exe -I -B tools\offline_replay.py
& .\app\brain\python\python.exe -I -B tools\offline_drive.py
& .\app\brain\python\python.exe -I -B tools\offline_model.py smart fast ui-mate-9b
& .\app\brain\python\python.exe -I -B tools\offline_voice.py
~~~

## Evidence and capability map

Offline screen layouts are synthetic. The live checks below used temporary Windows apps. Historical symptoms were reconstructed from event descriptions. No original screenshot is implied. Timings are single observations, not deployment latency estimates.

|Priority and capability|Implementation|Offline evidence and refusal|User check still pending|
|---|---|---|---|
|P0 observe desktop, inspect window, list windows, list controls, find control|parity.Capture and Tables, uia.inspect, window_actions.Desktop|Bounded foreground scan, numbered references and parent filtering. Changed scope, passwords, ambiguity or incomplete trees inhibit semantic actions.|Broader UIA coverage, modal ownership, nested and virtualized lists, display scaling|
|P0 open application, focus window, minimize, maximize, restore, close, move monitor|launcher, Router, window_actions.Runner|Routes distinguish app, tab, browser window and in-app location. No close process kill. A new owned dialog blocks verification.|Unsaved changes, repeated titles, multiple monitors|
|P0 invoke control, select item, expand, collapse, toggle, set value, focus|uia.perform, evidence.pattern and observed, host.DriveExecutor|Synthetic selection and activation are separate. Check runtime identity and state. Avoid a second invocation of an uncertain target.|Tree, editor, tabs, Settings and provider-specific patterns|
|P0 click, double-click, scroll, drag, type text, press key|host.DriveExecutor, winutil, window_actions, bundled executor|Signed scroll conversion, geometry, scope and stale guards. Input requires live consent. A wheel-only visual change stays unverified. Drag requires two endpoints. Releases remain enabled after cancellation.|Custom surfaces, covered controls, editable focus, held-button cleanup|
|P0 wait for change, verify state, finish task|evidence, verify, browser_actions, downloads, media, selfmail|Navigation needs address evidence. Focus, selection, wrong media, missing file or draft alone cannot establish the requested outcome. Consequential uncertainty stops retries.|Actual browser redirects, playback, downloads and mail confirmations|
|P0 remember result, ask user, correction and recovery|intent.Goal, sequence.Sequence, documents, runtime, handsfree|Synthetic recency, tied dates, Wikipedia replies, parent disambiguation and invoice-to-draft facts. Exact local file ordering requires an accessible directory and visible unique filename.|Verify a new document title and summary. General invoice drafting outside the fixture is unverified.|
|P1 speech and interruption|speech.features, handsfree.Session, live_voice, runtime, overlay|Energy modulation, zero crossings and duration filter. Stop and changing focus during a mocked target preview both produce zero actions. Generation and approval identity checks reject late events.|Human speech, background voices, varying music, takeover, captions and hotkeys|
|P1 service lifecycle, profiles and privacy|profiles.json, profiles.py, PanelHost, PanelBrain, mate, host|Profile choice and migration replay, hash and ownership checks, isolated loopback probes. Diagnostic run metadata omits raw prompts, titles, images and thought text.|Normal panel startup, occupied ports, OOM, crash recovery under sustained load, private Background client and live switching|

## User acceptance

Authorize Drive only in Freefall's consent sheet. Use a disposable folder. Say “Open File Explorer and go to Downloads”, “Go back”, “What screen am I on?”, “Search Wikipedia”, “Open source”, then “Minimize the browser”. Interrupt a harmless unfinished navigation with “Stop”. Expect the matching location, no browser switch on Explorer history, a read-only answer, one search, and no action after cancellation. Check the preferred and loaded models in Settings. Quit via the tray.

## Installed build and results, 22 December 2026

UI-Mate Q5_K_M and the matching F16 projector passed their pinned byte count and SHA-256 checks. The source revision is d66487fa0deb83cfbae88fc143d7d76987d3437a from mradermacher/UI-Mate-9B-GGUF. With Freefall closed, run the bundled Python with -I -B tools/setup_mate.py to revalidate local assets. The optional --download flag fetches missing assets. The successful gate set the preferred profile to ui-mate-9b. Only model, previous_model and mate_migrated changed. The UI settings loader independently returned ui-mate-9b. Keep the marker, settings, logs and model files local. Switch to Smart or Fast from Models. For settings rollback, quit first and restore backups/before-mate-settings.json and remove the validation marker or explicitly select Smart in Models.

### P1 isolated model gates and P2 comparison

All calls used an owned server on a temporary loopback port. All 33 layers offloaded with Vulkan on the RX 6700 XT in each run, one server at a time. All probe ports closed. Run tools/offline_model.py --compare ui-mate-9b smart fast for the benchmark. Each gate asks for Review, Archive on the changed screen, the two labels, a yes/no visual check and 7+5. The native second request includes visual history. These are inference-only times, one request per column and zero retries per run. Peak dedicated memory is sampled by PID.

|Model|Review ms|Archive ms|Labels ms|Yes/no ms|Text ms|Peak MiB|Pass|
|---|---:|---:|---:|---:|---:|---:|---|
|UI-Mate|7025|5808|2450|2265|281|7224|5/5|
|Smart|6533|2494|2353|2206|240|6594|5/5|
|Fast|7096|2292|1204|1080|197|4202|5/5|

History initially missed Archive at (222,105), then (274,133). Image-first messages, tool-response wrapping and excluding raw pixel history fixed it. The gate parsed (601,180) then (198,180), with 828 and 1232 input tokens, 65 and 60 generated tokens. Both landed inside the appropriate rectangles. Same-scope image history drops duplicates and resets at a scope change.

On three other layouts, synthetic accessible names resolved Details and Options and abstained on missing Inspect in 2–6 microseconds excluding UIA acquisition. Real model proposals on the same layouts were never actuated.

|Model|Details ms|Options ms|Absent Inspect ms|Present targets|False clicks proposed on absent target|
|---|---:|---:|---:|---|---|
|UI-Mate|4834|3751|3861|2/2|1/1|
|Smart|3654|2529|2949|2/2|0/1, abstained|
|Fast|4328|3084|3794|2/2|0/1, invalid reply|

The missing-target failure remains a raw vision risk. Explicit named-button requests now require a unique enabled accessible match in the current frame. Missing and ambiguous names prompt for a section. No second press follows an uncertain press. The policy tests cover those cases. Semantic routes bypass inference where possible. These small samples cannot establish reliability on custom controls. No Deixis model was installed. The later Silero update below uses the existing whisper.cpp runtime. P3 demonstration learning remains deferred.

### P0 full host replay with mocked OS and no model calls

12/12 expected outcomes. No wrong-window action or false completion observed across 12 runs. Both preview races dispatched zero input. Each folder task selects, invokes and reads the requested active location. Closed cases add launch. Each invoice case selects and invokes one synthetic file then transitions to a different viewer HWND. No retries, physical input, message transport or real documents.

|Request or race|Expected and observed|Total ms|
|---|---|---:|
|Fast, Maple already open / closed|Verified location|667 / 2317|
|Smart, Orchard open / closed|Verified location|530 / 3609|
|UI-Mate, Quarry open / closed|Verified location|514 / 3595|
|Harbor stop / focus switch in preview|Cancelled / asked|1524 / 1536|
|Find latest invoice, open, extract amount and draft|Verified USD 127.45 in unsent email|5183|
|Modified file / wrong viewer / conflicting totals|Withheld draft and asked|3665 / 3671 / 3666|

Sequence supports two to seven explicit steps combining known app launches, navigation and control states. The original request stays intact for other planning. The document path requires an active local Explorer directory, unique ordered file, visible filename, accessible selection and invocation, matching viewer title, a named document with readable child text and one supported currency and total. It checks rank again and verifies a serialized recipient-free email in memory. The draft appears in Freefall only. No mail account draft is created. Matching by title and metadata cannot disambiguate every same-name file. A correction can rebind to a prior Explorer process and directory when memory is enabled. Virtualized controls need a provider exposing ItemContainer plus Realize or ScrollIntoView. Offscreen and incomplete scans may require a user question.

### Live Windows checks, disposable fixtures only

|Path|Evidence|Total ms or outcome|
|---|---|---|
|UI Automation direct|Toggle Wrap lines, select Maple, enter synthetic text, invoke Review and read changed label|346 / 350 / 348 / 374. Old checkbox reference rejected|
|Private Drive host|Turn on Wrap lines / select Maple, two turns each, UIA state verified on a fresh revision|3880 / 3429, 0 inference|
|Scroll|Qt list did not expose ScrollPattern. Initial attempt unsupported. Guarded wheel retest confirmed common row displacement|Passed, no timing collected|
|Two same-title test processes|Focus A and B, reject stale frame, maximize, restore, minimize, restore, focus B, close B and A|104 / 103 / 132 / 2 / 6 / 6 / 104 / 52 / 52|
|Service tree|Startup initially failed to load Get-FileHash, then stalled on inherited stdin. Fixed module lookup and isolated child input. Test copy used temporary loopback ports, separate config and logs|Ready at 20.62 s, alias and all listeners checked|
|Fault injection|Stopped only the test-owned Turbo process, observed CPU Base readiness and transcription. Stopped test brain, owner detected exit and closed all listeners|Fallback 25.17 to 26.43 s, crash detected at 38.86 s. Exit 1 expected|
|Shutdown|Closing stdin gave exit 0. Terminating probe owner also released owned services via a Windows job object|No remaining test listeners|

No real microphone, account, mail, browser download, UAC prompt or personal document was exercised. Normal tray startup, real speech, account transitions, multiple monitors, genuine browser media and download outcomes, virtualized provider compatibility, extended load, and end-to-end visual actions outside controlled fixtures remain unverified.

### P1 speech

Whisper Turbo Vulkan, English, synthetic Piper clips only. Fixed synthesis with 300 ms outer silence gave 4/4. Open File Explorer, Go to Downloads, Actually the second one, and Stop took 229 / 208 / 221 / 229 ms respectively for recognition. The separate 1.5 s endpoint remains unchanged. Repeated navigation segments were collapsed after a doubled correction was observed. Clipping, hiss, tones, taps, silence, pause, late callback and approval races have offline coverage. The two-frame onset can interrupt before the final transcript. Live stop latency has not been measured.

Three variable synthesis runs using tools/offline_voice.py --variable yielded 11/12 exact normalized transcripts. Stop took 1071 / 1805 / 999 ms. The first was discarded after an ambiguous recognition. Short ambiguous results can only be resolved as cancellation by a secondary Base CPU check using an in-memory pipe. A failed or uncertain check produces no replacement command. Real noise, music, other speakers and accents remain risks. Keep double Esc and Ctrl+Alt+X available.

### Policy replay detail

113/113 synthetic checks. Timings exclude real desktop input and model inference. Each assertion ran once in the final pass.

|Assertion|ms|Result|
|---|---:|---|
|action fast|0.284|Pass|
|action smart|0.035|Pass|
|action ui-mate-9b|0.152|Pass|
|native XML|0.236|Pass|
|malformed 0|0.01|Pass|
|malformed 1|0.018|Pass|
|malformed 2|0.004|Pass|
|malformed 3|0.005|Pass|
|malformed 4|0.005|Pass|
|malformed 5|0.006|Pass|
|malformed 6|0.004|Pass|
|malformed 7|0.004|Pass|
|malformed 8|0.004|Pass|
|malformed 9|0.004|Pass|
|malformed 10|0.008|Pass|
|malformed 11|0.171|Pass|
|malformed 12|0.013|Pass|
|malformed 13|0.009|Pass|
|malformed 14|0.005|Pass|
|malformed 15|0.001|Pass|
|literal|0.062|Pass|
|edge|0.007|Pass|
|crop padding|0.004|Pass|
|negative display|0.008|Pass|
|scroll sign|0.018|Pass|
|Go to downloads|9.657|Pass|
|Switch to Quarry|0.132|Pass|
|Open the file manager and go to Orchard|0.334|Pass|
|Switch to Atlas and then go to Moss|0.075|Pass|
|file is not a URL|0.03|Pass|
|unfamiliar text|0.006|Pass|
|open manager|0.051|Pass|
|go back|0.023|Pass|
|Minimize ChatGPT|0.094|Pass|
|Close browser tab|0.073|Pass|
|Close browser window|0.083|Pass|
|screen|0.287|Pass|
|summary|0.003|Pass|
|navigation correction|0.606|Pass|
|latest correction|0.146|Pass|
|Wikipedia prompt|0.001|Pass|
|Wikipedia reply|0.033|Pass|
|action word topic|0.517|Pass|
|independent|0.059|Pass|
|focus insufficient|0.165|Pass|
|selection insufficient|0.007|Pass|
|breadcrumb|0.043|Pass|
|activation recovery|0.002|Pass|
|tree expanded|0.006|Pass|
|tree collapsed|0.004|Pass|
|toggle|0.003|Pass|
|plain focus|0.002|Pass|
|wrong scroll|0.002|Pass|
|right scroll|0.003|Pass|
|duplicate|0.269|Pass|
|parent|0.005|Pass|
|protected|0.002|Pass|
|wrong generation|0.004|Pass|
|wrong revision|0.002|Pass|
|takeover|0.001|Pass|
|repeat click|0.006|Pass|
|wrong track|0.13|Pass|
|blocked download|0.003|Pass|
|draft only|0.041|Pass|
|uncertain send|0.005|Pass|
|migration|0.005|Pass|
|missing projector|0.003|Pass|
|crash fallback|0.002|Pass|
|second PDF|0.825|Pass|
|unknown dates|0.01|Pass|
|wrong document|0.096|Pass|
|right document|0.02|Pass|
|ambiguous dates|0.013|Pass|
|synthetic invoice draft|0.474|Pass|
|switch app invalidates references|0.002|Pass|
|private scope|0.001|Pass|
|modal|0.007|Pass|
|silence|0.475|Pass|
|steady tone|0.579|Pass|
|tap|0.504|Pass|
|modulation|0.575|Pass|
|stop partial|0.036|Pass|
|partial clause|0.119|Pass|
|no phantom|0.002|Pass|
|early interrupt|0.003|Pass|
|pause|0.002|Pass|
|endpoint|0.001|Pass|
|late transcription|0.001|Pass|
|final only|0.001|Pass|
|obsolete approval|0.001|Pass|
|absent button|0.175|Pass|
|duplicate button|0.008|Pass|
|button pane|0.011|Pass|
|uncertain button|0.005|Pass|
|draft never sends|0.015|Pass|
|draft recipient blocked|0.004|Pass|
|partial stop invalidates later final|0.001|Pass|
|obsolete ordinary final|0.0|Pass|
|clipping|0.941|Pass|
|broadband hiss|1.306|Pass|
|repeated segments|0.168|Pass|
|literal repetition kept|0.005|Pass|
|clarification slot|0.319|Pass|
|changed folder|0.047|Pass|
|new explorer|0.004|Pass|
|four steps in two applications|2.253|Pass|
|common motion|0.022|Pass|
|unrelated motion|0.011|Pass|
|wrong scroll direction|0.009|Pass|
|virtual reveal|0.013|Pass|
|virtual reveal limited|0.009|Pass|
|no replacement from ambiguous stop|0.059|Pass|
|short stop confirmed|0.039|Pass|
