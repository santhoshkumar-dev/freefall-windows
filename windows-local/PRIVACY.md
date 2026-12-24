# Privacy

## Using Freefall by voice

| What | Where it goes |
|---|---|
| Your voice | Stays on this PC when "Keep my voice on this PC" is on. A first start by voice sets it like that. It is not saved. |
| What you asked for, as text | To the provider of the model. Fixed commands such as "stop", "scroll down", "show numbers" and dictation do not go there. |
| What you ask for, when it is no fixed command | Your words, a picture of the window in front and the names of what is on it, again after each action until the task is done. So whatever you can see in that window can be in the picture, also a private chat or document. Password fields, recognised secrets and other windows are painted over first. That can miss something. Sign-in pages, password managers and windows of administrators are never sent. |
| Research on a page | The text of the whole page, also what is scrolled away, and the names of its links. Lines that look like secrets are left out. The addresses of the links stay on this PC. |
| What Freefall draws on the screen | It is in no picture. A short description of it in words goes along, such as "Nina 0" and its place, so that you can say "make it red". |
| What is playing | The title of the song or video that Windows shows in its media controls, with each of these requests. |
| Passwords, user names and codes that you say after "save a login" or "log me in" | Stay on this PC. They are not shown, not logged and not sent. |
| Saved logins | In a file in your Windows profile, encrypted for your Windows account. Other programs that run under your account could open it unless you set a passphrase. |
| "Remember that …", own words and own commands | In plain files in your Windows profile. A fact is sent along only when your request has to do with it. Freefall refuses what sounds like a password. |
| Logs | Actions and results, for finding mistakes. They can contain names of windows and the words of your requests. |

Do not say a password outside of the sign-in commands. Freefall recognises many of them by the words around them, not all.

---

## Cloud privacy

Local is the default. Cloud mode blocks private and redacted-input tasks and hides Background. Provider checks in Models are explicit. Discovery sends a key and a catalog request. Generation checks send a synthetic prompt with separate approval.

A cloud inference request sends the submitted task text, the selected model and Freefall's fixed instructions. Plain text requests attach no screenshots, accessibility information, files, audio or conversation history. Freefall blocks identified protected windows and recognizable credential and payment patterns. Free-form text detection cannot recognize every secret. Keep confidential requests in Local.

Keys are stored in Windows Credential Manager, scoped to the provider and HTTPS base URL. Preferences and process arguments carry no saved keys. Cloud responses do not enter task memory, and provider error bodies do not enter logs. Requests use certificate-validated HTTPS and reject redirects. Provider retention policies apply. OpenRouter may send the request to the host serving the selected model.

## Gemini Live audio

When continuous listening is active, the microphone streams 16 kHz mono audio to Google, including pauses and nearby sounds. Listening can incur charges even if Freefall takes no actions. A visible indicator stays on while the bar is hidden. There is no wake word or speaker identification. Audio is not saved by the live session. A disconnection clears pending speech and triggers bounded retries. Turn off the microphone, say “stop listening”, or use Ctrl+Alt+X to disconnect. Startup listening requires a separate setting.

In single-clip mode, finishing the recording submits audio directly if enabled, otherwise the app asks first. Temporary playback files are removed during normal operation. Drive uses the input transcript. Live voice receives no camera or screen feed.

## Foundry testing

With Foundry selected, microphone audio still streams to Google when "Listen with Gemini Live" is on. If that is off or fails, each spoken phrase goes to the Azure account in the chosen `.env` file instead, and silence stays on this PC. Tasks, window images and control labels go to that Azure account. Direct sending to Foundry is a separate switch from Gemini's and is off by default. Spoken replies use the Windows voice and send nothing.

## Cloud Drive observations

Cloud Drive scopes observations to the foreground app and explicitly named apps. Direct Gemini submission skips per-task review. It can send redacted screenshots of those apps and visible accessibility control labels. Screenshots may include visible documents or page contents. No file attachment, raw accessibility tree or unrelated window is sent. Use disposable test fixtures for benchmarking and decline if a window contains confidential data. Redaction cannot recognize confidential information shown as arbitrary ordinary page text. Protected windows, detected credential fields and captures whose foreground identity changed are blocked before upload.

## Free Gemini keys

Google states that it uses content sent on the free tier to improve its products. For Cloud Drive that includes screenshots of the window in front. Paid use is excluded. Use a key from a billed project before working with anything private.

## Direct Gemini submission

Run or Enter can send text immediately. View sends one image of the chosen window only when + Window is selected. Drive can make several paid requests with current window screenshots and control labels. The bar identifies automatic mode and the provider. Turn off direct sending under Settings → Privacy to restore the review sheet. Turn off Automatic Drive under Settings → Safety to require session approval. Voice submission and execution are separate controls in Settings → Voice.
