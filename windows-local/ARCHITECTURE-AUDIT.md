# Architecture audit · 22 December 2026

**Verdict: the safety design is right. The structure around it needs work before more features.**

## Sound, keep it

- The desktop app, the task worker and the voice worker are separate processes. A crash or stop in one does not take down the others.
- Model replies are treated as untrusted. One command is parsed per turn, and every click is rechecked against the window, the pixels and protected fields before and after the pointer moves.
- The key stays in Windows Credential Manager. Requests go over HTTPS with no redirects, and logs carry fixed categories only.
- Local shortcuts answer common requests in about a second with no model call.

## Needs work, in this order

1. **The installed app has no version control.** It is edited in place and copied to the checkout by hand. That is how a test-only window filter and a call counter reached everyday use. Make the checkout the source and install from it with one script.
2. **`ffdrive/host.py` does too much.** It has about 1,900 lines, and `run_drive` alone holds the executor, planner stream, verifier and takeover logic as nested functions sharing variables. Most bugs fixed today lived there. Split it into executor, planner and verifier modules with an explicit state object.
3. **Refusals are decided by matching words in messages.** "refused:" ends the task and "stale:" retries it. One wrong prefix made about 1 in 10 screenshots able to stop a task without explanation. Use typed results.
4. **Four places interpret a request:** `router`, `window_actions`, `sequence` and `evidence`/`documents`. They overlap through regular expressions, so a word like "please" could change the route. Use one ordered table with one test per phrase.
5. **The app depends on private methods of the bundled library.** Its fixed 8-second check limit dropped slow Gemini answers. Pin the library version and add a test for each overridden method.
6. **Each task spends more Gemini calls than it needs.** A single click takes about three: decide, finish, check. Let the model return the action and its expected result together, then check locally where Windows can confirm it.
7. **Gemini sees single 1024-pixel screenshots, not a live view.** Tiny targets lose detail. Test 1536 pixels on cases 018 and 078 once quota allows.
