# Cloud integration

Cloud Drive uses Freefall's existing Windows planning loop. The provider receives the current task, redacted foreground-window image, control labels and the outcome of prior steps in the task. It responds using the same command language consumed by the local executor. App scope, foreground identity, control geometry, stale-frame checks, takeover and Stop still govern dispatch. Local UI Automation and other deterministic Windows evidence remain the primary way to verify completion.

Cloud mode does not load the local vision or speech models. View supports cloud text answers, one optional window image, and Gemini Live continuous listening or push-to-talk. Drive adds the shared multi-step desktop execution path. Hybrid retains local Drive. Background is outside the Cloud Drive implementation.

With review enabled, Freefall displays the apps in scope before sending a request. Direct Gemini mode uses the submitted command as approval to share the foreground app and named task apps. Unexpected foreground apps, protected fields and stale captures stop cloud inference. Cross-app tasks should name their apps. Visible documents can appear in an approved screenshot. Freefall does not attach source files or earlier conversation history.

Cloud Drive supports Gemini and the existing OpenAI Responses, Claude Messages and compatible vision adapters. Select a model that accepts image input. Cohere and Perplexity currently retain text-only View support. Cloud requests use provider API keys in Windows Credential Manager. A provider response never executes outside the Windows command parser and guarded executor.

## Compare Local and Cloud

Use the same disposable fixture and start from the same app state. The **Benchmark** button in Drive or **Settings → Models → Benchmark model planning** bypasses deterministic action selection in both modes while retaining the same execution and verification checks. Leave it off when measuring the whole application as a normal user. Turn on **Save benchmark metrics locally** to record model ID, action timings, token counts, verification and task status under logs/runs. The log does not store screenshots or credentials. Cloud response receipt times include the full request because cloud planning currently consumes one complete reply per turn.

## Command bar and automatic control

Ctrl+Alt+F opens or hides the command bar. Click the model name to open Models. The main bar expands for answers and action history. Settings → General → Run onboarding again reopens the five-step walkthrough.

In Gemini Cloud mode, **Settings → Privacy → Send tasks directly to Gemini** skips individual request sheets. **Settings → Safety → Automatic Drive** also skips session approval. With both on, **Settings → Voice → Run spoken Drive commands immediately** runs a completed transcript when the source window is unchanged. Turning off automatic voice submission leaves the words in the editor. These choices persist across restarts. A misheard command can cause unintended input. Use Esc twice or Ctrl+Alt+X to stop a task. Sensitive operations can still require confirmation or be refused. Emergency stop cancels current work and leaves saved preferences in place.

## Image strategy

[Gemini Helium](https://aistudio.google.com/docs/models/gemini-helium) handles Drive. As in Google's [computer use loop](https://aistudio.google.com/docs/computer-use), the planner sees discrete screenshots. Freefall uses its own action syntax to share the local executor and benchmark checks. A screenshot is tied to a specific observation and control table. The executor checks for stale targets before input. A fresh frame follows each action. [Gemini Live 1](https://aistudio.google.com/docs/models/gemini-live-1) supports streaming video, but Freefall streams audio to Live and sends task screenshots to the selected planner. No idle video stream runs.

View's **+ Window** attaches one window to the next submitted typed question. The worker checks window identity, title, position, protected controls and masks, then renders only that HWND. It never falls back to a desktop screenshot.

## Voice session lifecycle

The Qt controller in ffdesk/continuous.py owns the microphone independently of Drive. A dedicated worker in ffdrive/live_session.py forwards 100 ms PCM frames over a bidirectional Gemini Live WebSocket. Google detects silence and turn boundaries. Only input transcripts enter the command path. Model speech is discarded. The first partial transcript interrupts an active ordinary task. A replacement waits for teardown. Provider disconnects discard unfinished speech. The one-clip path remains available.
