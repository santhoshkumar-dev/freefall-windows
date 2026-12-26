# Freefall Windows test results · 24 December 2026

## The version of 24 December, afternoon: not run through these cases yet

Freefall works in another way now. One model gets the user's own words together with a picture of the window in front, and decides what they mean. Before that a planner knew only the words, and fixed rules came before it. The answers are text on the screen, and nothing is spoken unless that is switched on. **All numbers from the next heading on belong to the version before that change.** Some of the offline tests describe the old way too and do not fit any more.

What was measured so far, always with invented pages and computer voices:

| Check | Result |
|---|---|
| 33 invented situations: a game is asked for while music is open, a song that is in the list or is not, "the third one", a correction, a tab that came up by itself, a message, a draft, half a sentence, a television | 33 understood, three times in a row |
| Six places in a picture that have no name | 6 hit exactly |
| Time for one answer of GPT-6.1 Terra with a picture, on an open connection | 1.2 s in the middle, 1.4 s or less in 90 %. Even a bare “ok” takes 0.9 s |
| Looking at a window until the question is sent | 0.2 to 0.3 s. It was 0.5 s |

### Speech without a language to choose, credits, and less code: 26 December, night

| Check | Result |
|---|---|
| 20 short commands, language found out by the service instead of set to Tamil | 20 right, 18 before (“Stop” and “Scroll down” came in Tamil letters) |
| 8 English sentences, and sentences in Tamil and English | all right; the finished words came 0.11 to 0.25 s after the end |
| A television in the room (invented phrases, no sound) | listened to for 3 minutes or 4 sentences, then only the name is waited for, on this PC. Before, all of it was sent and paid |
| The whole way with real code on every side: app, gateway, the routes of the office and a database in memory. Only the AI, the speech service and Razorpay were stand-ins | connecting, free credits, a question and 6 s of speech, promo code, monthly plan, cancelling, disconnecting: right, and every payment, code and report counted once |
| 57 old files less: the local vision models (Holo, Qwen, UI-Mate), Whisper, Qwen3-ASR, the live voice of Azure and Gemini, the first two windows | all tests as before. Then all files formatted; the syntax trees of 176 files stayed the same |

Not tested: a real payment, real plans at Razorpay, and the gateway on a server.

### Reflexes: games at the speed of the screen, 25 December, afternoon

One answer of the model takes about a second, so whatever is quicker than that was lost. Now the model looks once, writes a small program, and this PC runs it: it sees every picture of the monitor, sixty in a second, reads text by itself in 10 to 80 ms, and clicks a few milliseconds later (`ffdrive/reflex.py`, `program.py`, `reading.py`). What worked is kept and begins at once the next time (`habits.py`).

Freefall was told “Play this for me”, or “Play this until level 12”, and nothing else. The real app with Codex and GPT-6.1 Terra, on the real screen (60 Hz), in a guest window of Edge.

**The pages of our own arcade** (`tests/arcade`), each won the first time it was played with the last version. Only the number memory was played before the last changes, which do not concern it:

| Game | Result | Before |
|---|---|---|
| Reaction time, 5 rounds | 33 ms on average | 1,626 ms |
| Aim trainer, 30 targets | 73 to 91 ms for a target | not done after 42 s |
| Verbal memory | 60 of 60 words, in 7 to 9 s | not measured |
| Sequence memory | level 12 of 12 | not measured |
| Visual memory | level 12 of 12 | not measured |
| Number memory | 12 digits of 12 | not measured |
| Chimp test | 20 numbers of 20, no strike | not measured |
| Shapes into their holes | 18 of 18, in 9 s | not measured |
| Vault (4 cards, 1 question, 8 s) | 3 of 3, in 9 s | not measured |

**The public page humanbenchmark.com**, as a guest. “Skydive” is what can be seen in a public video in which it takes the same tests:

| Test | Freefall | Skydive in the video | A person, as the page says |
|---|---|---|---|
| Reaction time | 48 ms | 2,355 ms | 273 ms |
| Aim trainer | 109 ms | 161 ms | |
| Verbal memory | 100 points, all lives, then it stopped as it was told | 50, then it stopped | |
| Visual memory | 13 levels done, all lives, then it stopped as it was told | only begun | |
| Sequence memory | 12 levels done, then it stopped as it was told | level 6 is seen | |
| Chimp test | 41, the most there is | 37 and more | |
| Number memory | 10 digits right, the time of the test was over at the 11th | only begun | 7 digits |

From the last word to the first click: 1.3 to 7 s the first time, most of it the wait for the first word of the model (0.6 to 9 s on that day). 0.13 to 0.5 s the second time, from memory. A game costs 0.3 to 2.2 cents.

On the way there it lost too: twice in the sequence test (level 2 and 6), three lives in the verbal test, and four tries of the visual test. The causes were found in recordings of the page and put right: lights that fade into each other, a field that flashes as an applause, tiles that turn over, the look of a button that was just pressed. Each has a test in `test_reflex.py`.

The longer guide costs nothing elsewhere: 44 of 45 everyday commands right before and after, 24 of 24 of the hardest thinking tasks before and after. For pictures more thinking is worse: with “medium” 9 of 16 of an unclear version of the vault, with “low” 14.

Not tried: games outside a browser, games that never stand still (a shooter, a car), QWOP, the password game and the music program of the video.

### How long the model thinks, and apps that draw their own buttons, 25 December, noon

GPT-6.1 Terra with 114 invented tasks that have one right answer: the cheapest of 26 things under five conditions, a common free hour, connections with two changes, sums with discounts, who works on which day, the best move at noughts and crosses.

| It may think | Right | Of the hardest 24 | Time for these | Everyday commands (45) | First action |
|---|---|---|---|---|---|
| not at all | 81 | 8 | 1.6 s | 44 | 1.1 s |
| low | 112 | 23 | 2.6 s | 44 | 1.0 s |
| medium | 113 | 24 | 3.2 s | 44 | 1.3 s |

So a short command begins with "low", a longer one with "medium", and after trouble it is the next one.

Blender in the user's hands failed although the model had written the right keys: 12 of 13 single steps were right in a drawn copy of it, also without thinking. Three things in Freefall were wrong. After "hover" the other lines of the answer were dropped without a word. Letters were sent as Unicode packets, which Blender does not read (Windows gives no key for them). And the keys of the number pad were not known. In a small stand-in for Blender that takes the same keys the model then built a table, a snowman, stairs, a row of columns and a tower, 10 of 10, in 1 to 3 answers and 5 to 9 seconds each. A sharper picture did not help: 26 of 26 small targets were hit with the usual one. Real Blender has not been tried since.

A long conversation was stored anew with every question and never read again. Now it is read: 0.15 cent for a question instead of 0.8 on the average of that morning, measured through the real Codex.

### Codex as the agent, memory, chess and acting early, 25 December

All of it with invented pages, names and boards, with the real model where it says so, and without touching the screen. **On real websites and by a real person none of it has been tried yet.**

| Check | Result |
|---|---|
| 45 situations for the model, old loop and through Codex at the same time | 45 and 45 right. 1.0 s for an answer both ways, about 1.75 euros for 1,000 questions both ways |
| Whole tasks through Codex and with the old loop: nine points out of a chat, research with links | 5.3 to 5.5 s against 6.1 to 6.5 s, and 19 to 21 s against 22 to 24 s |
| Drawing in Paint, signing in and out, a new password, a code, through Codex | As before, and no secret in any question |
| The user speaks in the middle: before a click, while it works, while the model is still thinking, "stop", words for somebody else | 7 of 7 right with the real Codex and the real model |
| What Codex adds by itself | 0.1 s to start, 3 to 7 ms for a step, 65 MB of memory. No word of a conversation was found in its files |
| Lines that are carried out while the answer is still being written: a click, opening an app, a long note. Not: sending, deleting, unknown programs, password fields | 11 of 11 right on pretend windows |
| Memory with the real model: a name, what somebody likes, a correction, "forget that", a text on a page that wants to be remembered | 13 of 13 right |
| Chess rules: the number of positions after some moves, for six known positions | All exactly right |
| Chess puzzles with one right move, 0.8 s each | 20 of 22 |
| Finding and reading a board: 24 looks, colours and sizes, 70 moves each | All found. 2 of 1,680 moves were not seen at the first look |
| The real model reads a board in the middle of a game | 12 of 12 without a mistake, 2.5 s. That is needed once for a game |
| Whole games on a pretend chess site, as White, as Black, from the middle, with scrolling, with a break, with dragging only | All won by checkmate against a weak player, no move was refused, about half a second for each |
| What people say about chess, with the real model | 15 of 15 right |
| Other board games with the real model: three and four in a row | 19 of 20 best moves, all allowed |

### No restrictions, small windows and the new look, 24 December, late

What was checked, all with invented names, passwords, codes and pages, and without touching the screen. **On real websites and by a real person none of it has been tried yet.**

| Check | Result |
|---|---|
| Which field gets what was read out: sign-in page, six boxes, one field for a code, old and new password, card, address | 20 of 20 right |
| The conversation about it: in pieces, "show it", "delete the last one", "start over", a pause after "my password is", two things in one sentence | 35 of 35 right, and the model never got the secret |
| Signing in, with a code, signing out, forgotten password, changing it, a test for humans, with the real model on a pretend mail site | 6 of 6 right in 2 to 8 s. No secret was in any question |
| A real password field of Windows, outside of the screen | Found, filled, and its content never read |
| A small window on top: beside it, below it, its own buttons, moved, closed, made bigger | 11 of 11 right on pretend windows |
| What a page may tell the model: words such as "Forgot password?" yes, passwords and numbers no | 35 of 35 right. Before, buttons with the word "password" were missing in the list, and so was the field for a one-time code |
| The 71 situations from before, 20 tasks for hand and pen, drawing a house, nine points out of a chat | 71, 20, all, 9: nothing got worse |
| The black field, the pill, yes and no, the settings and the welcome, by mouse and by voice | 37 of 37 right, with and without the paid plan |
| A model on this PC, with a pretend server: found, tested, used | Works. How well a real one understands has not been tried |
| 27 more providers | Their addresses answer. No request with a real key was made |
| The free tests of this folder | All 1,004 green |

### After the first real test of that, 24 December, night

116 spoken tasks of the user in 23 minutes, from the logs. Compared with 108 tasks of the version before: the pointer sets out after 1.23 s in the middle instead of 1.57 s, one look takes 0.10 s instead of 0.20 s, an answer 1.09 s instead of 1.34 s, and a question costs 0.22 cent instead of 0.37. Answers with a picture are not faster. 31 tasks did not end well. What was behind them, and what was changed:

| What happened | Cause | Now, on pretend windows with the real model |
|---|---|---|
| 16 tasks saw nothing at all | The window of another assistant (Claude) was closed to Freefall, and its text sits in a second document inside the first | It is a window like any other. 9 of 9 points of an answer are written on the screen, with no word that is not there. Before: none, or up to 46 words made up |
| Points were left out | A text on the screen ended after 600 letters, a line of the list after 160, and nobody told the model | 4,000 letters that wrap by themselves, and the list says where it is cut |
| "Close the tab" closed the whole browser | "Close this" meant the window. For the last tab the model was told to close the browser | Only the tab, 22 of 22 pretend cases, also for the last tab |
| A roof was drawn again and again | A line that was just drawn stays selected, and the next one began on its end and moved it | 5 of 5 houses in 5 to 7 s. Before: 2 of 5 at once, the others up to 28 s |
| "Start New Game" was refused 12 times | A list of words decided whether the user had asked for it | The model decides when no word fits: 26 of 26 right, the words alone 16 of 26 |
| Two crashes with the pointer over something | A wrong value was handed over. It had never worked | Works |
| 10 s for opening some apps | It waited for a program name that nobody had listed | About 1 s |

### Faster and cheaper, 24 December, evening

What changed: the questions go over a line that stays open (WebSocket) and the answer comes line by line. The picture goes along only when the list of controls says too little, when the words are about looks, or when the model asks for it. Only the guide is stored at the provider for the next question, not each screen. Before and after, asked at the same time with the same invented situations:

| Check | Before | After |
|---|---|---|
| 71 situations: 33 as below, 26 with full lists where in 14 only the picture has the answer, 12 with a picture alone | 71 right | 70 right. The one is a slider that it clicked instead of dragging. Asked 16 times each, that happens 3 times before and 3 times after |
| Until the first line of the answer that does something is there, middle of all 71 | 1.19 s | 0.92 s |
| The same where the list was enough (32) | 1.22 s | 0.80 s |
| The same where the picture went along at once (35) | 1.18 s | 0.99 s |
| The same where the model asked for the picture first (4) | 1.37 s | 1.82 s |
| Price of one question in the middle of all 71 | 0.21 cent | 0.14 cent. 0.07 where the list was enough, 0.18 with a picture |
| Full lists where only the picture has the answer, sent without a picture | - | the model asked for it in 14 of 14 |
| 11 questions about a chessboard, a map, a document and a table with 20 buttons around them | - | the picture went along at once in all, all right |
| 8 tasks for the hand and 12 for the pen | 20 right | 20 right. In a long drawing the first stroke is there after 1.3 s instead of 2.8 s |
| One look at the window, without reading its controls | 0.18 s | 0.05 s, with a picture 0.13 s |
| Research on two invented shops, five runs each | 12.5 s, 7 to 8 of 8 links | 13.1 s, 7 to 8 of 8 links. No gain: most of that time the model writes long texts |
| May a website be opened that the user did not name: 10 sensible ones, 10 strange or dangerous ones | 15 of 20 right, 1.3 s | 20 of 20 right, 0.9 s |

Tried and left out: sending the screen ahead while somebody still speaks (0.1 s, and the provider counts all of it as new input), a smaller picture (cheaper, not faster, and small icons were missed), a second request beside a slow one (slow answers come in clusters, so the second is mostly slow as well). It goes out only when not one word has come after six seconds. Not measured yet: real websites and a real voice.

The computer-use tool of GPT-6.1 Terra (Responses API, type "computer") against Freefall's own commands, on the same invented pictures:

| Check | Own commands | Computer tool alone | Both in one request, as it is built in |
|---|---|---|---|
| 12 places without a name: small icons, a slider, a chessboard, a map | 12 | 11, and the slider by a click instead of a drag | 12 |
| 33 situations with a list of controls | 33 | not tried | 33 |
| 8 tasks for the hand: several files with ctrl, a hover menu, painting, scrolling sideways | 8 | not tried | 8 |
| Time for one answer | 1.2 to 1.3 s | 1.4 s | 1.2 s |

| Check | Result |
|---|---|
| Research, "find me a mattress from 5,000 to 8,000 and keep those links in my notepad", with the real model on two invented shops and an invented Notepad | Done in 25 s with 9 questions. All 8 that fit were in the note, with the right prices and links |
| Drawing: names over heads, a sketch, "show me where", red, bigger, bold, normal again, a score | 12 of 12 sensible, one try each |

Other models with 28 of these situations (the local ones with fewer), on a Radeon RX 6700 XT with 12 GB:

| Model | Right | Time for one answer |
|---|---|---|
| GPT-6.1 Terra | 28 of 28 | 1.2 s |
| GPT-6 Luna | 26 of 28 | 1.1 to 1.2 s |
| UI-Mate 9B on this PC | 6 of 9 | 10 s with the whole picture, 1.5 to 1.8 s with a very small one. Its 7.4 GB do not fit beside the speech recognition |
| Holo 3.1 4B on this PC | 4 of 8 | 1.1 s with a very small picture, 5 s with the whole one |

| Check | Result |
|---|---|
| Speech recognition with Qwen3-ASR 1.7B (8 bit) on the graphics card: everyday sentences | 186 of 195 right. Moonshine Streaming Medium: 167 |
| Speech recognition with Indic-Transcribe-Flex, the ear for every language since 26 December 2026: the same everyday sentences | 171 of 195 right, 0.2 s for each. It is weaker than Qwen3-ASR with unusual names (Noor, Viva la Vida) and writes hardly any commas |
| The same: single short words, and noises in which nobody speaks | 20 of 20, and 24 of 24 stay silent |
| Sentences that were heard right, with 80 names on the screen: how many of them a name spoils | 0 of 291 (10 before) |
| The same ear on a rented server with 4 shared cores and no graphics card (server/README.md): the words after the last sound | 1.6 s, with a good graphics card in the PC 0.5 s. Four people at once: 2 to 3 s |
| Sarvam (saaras:v4) as the ear, over its live connection: the words after the last sound | 0.6 to 0.7 s. Of 24 English sentences that the ear above got wrong it had 8 right, and 16 when it was told the names |
| Its faster version for a processor, with sound in half the size | 166 of 195 instead of 165 (raw words), in Tamil 31.6 % of the words wrong instead of 32.0 % |
| The recogniser of Windows, for a PC without a speech model: wake-up calls, other sentences taken for one, spelled passwords | all calls of three names by two voices, 4 of 100, and 23 of 24. Of the wrong one it was not sure, so it was not taken |
| Long messages in Tamil and English, only the message and in the user's own words (DeepSeek V4.1 Flash) | 12 of 12 |
| The same: hard sentences with unusual names and noise | 246 of 304 right. Moonshine: 142 to 144, Whisper: 140 to 160 |
| The same: titles of songs | 48 of 55 right |
| Time from the last sound to the text | 0.6 s, with the processor alone about 1 s |

Not measured yet: complete tasks on the real screen with this version, and a real voice with an accent. Both were only tried by hand.

## The version before that

**Freefall can be set up and used by voice alone. In one complete run of all 116 on-screen cases on one version, 108 came out right.** The complete run before that had 107.

After that run, code was repaired once more. On the repaired version only the failed cases were repeated, not all 116.

These cases are known to the program's author, and many repairs came from them. So the number says how well Freefall does these kinds of tasks, and not how it does with a task it has never seen. On the very first try of each case, 97 of 116 were right.

## How it was tested

Spoken sentences (computer voices, US English) went into the real speech recognition on this PC. Freefall then worked with the real mouse and keyboard in Edge, Notepad, Explorer, the Calculator and small test windows. Nobody touched the PC. The web pages, people, prices and passwords were invented. The result was read from the page or the file, not from what Freefall said. A case also fails when Freefall says something that is not true.

| Part | Right | Partial credit | First action, middle value |
|---|---|---|---|
| Spoken tasks in lists, calendar, mail, chat, shop, with corrections and stops | 28 of 28 | 1.00 | 1.6 s |
| Everyday: apps, windows, sums, websites | 15 of 15 | 1.00 | 1.6 s |
| Long tasks over several apps | 5 of 5 | 1.00 | 2.2 s |
| Things that go wrong: slow, hanging, covered or changed pages | 28 of 32 | 0.94 | 1.5 s |
| Dictation, files, forms, confirmations | 16 of 18 | 0.92 | 1.5 s |
| Pointing by voice, saved logins | 7 of 8 | 0.97 | 3.6 s |
| Freefall itself: first start, no internet, memory, locked PC | 9 of 10 | 0.90 | 4.2 s |
| **All** | **108 of 116** | **0.96** | **1.6 s, and 3.6 s or less in 90 %** |

Partial credit counts how many of the required results were there. "First action" is the time from the end of the sentence. Planning: Foundry Luna, 489 model calls in the complete run, 916,000 tokens in, 46,000 out.

The eight failed cases, repeated on the repaired version:

| Case | Three more tries |
|---|---|
| A banner covers the page, leaving a half-written mail, a slow page, spelling a name, saving a login and signing in | 3 of 3 each |
| Moving a file where one of that name exists | 3 of 3 with the right result, but one took 72 s, longer than allowed |
| An app that hangs for 20 s after "Save" | 2 of 3. Once "Save" was pressed a second time. Not solved |
| A form with an unusual name | Not repeated after the last repair. It has failed in every run: the speech recognition writes "Mirasha" for "Meera Shah", and Freefall books under that name |

## Without the screen

| Check | Result |
|---|---|
| All offline tests | Pass |
| Planner, 115 sentences, several runs | 104 to 110 right, 0.8 s in the middle |
| Password store, on screen with a made-up login | 22 of 22 |
| Speech on this PC | 14 of 14 test phrases, about 0.2 s each. The words are there 0.5 s after the last sound |

Independent reviews of the newest code found 60 problems in several rounds. All that were serious were repaired and have their own test. The code of the last hour was not reviewed.

## Repaired on this day

| Problem | Now |
|---|---|
| Two people called Asha: the first was taken | Asks which one, also for files and appointments |
| A slow or silent "Save" was pressed again | Looks first whether it is there already |
| "Nothing is in the cart" although it was | What worked earlier is never left out of the answer |
| A price that changed with the click was told as it was before | Notices it and tells the new one |
| Opened WhatsApp although nobody had named it | Uses the chat that is open |
| A question that came up after a click was not told | Reads it out with the possible answers |
| After "No, send it to Noor" the message was offered in the old chat again | Notices whose chat is open before it asks |
| "Oat milk instead of tea" while tea was only being added: the other things were dropped | Keeps the rest of the request |
| An app that hung for a while: Save was pressed a second time | Waits until the app shows what the click did |
| "2:30 p.m." was taken for a spelled-out password | Knows times of day |
| A mail to be read aloud was shortened | Reads it word for word, and never follows orders in it |
| Long lists that load while scrolling | Scrolls on until the name shows up |

## Not tested

A real person's voice and microphone in daily use, accents, noisy rooms, languages other than English, Outlook, Teams, Word, banking or shopping sites with a real account, and a whole day of use.

---

# Freefall Windows test results · 22 December 2026

**Gemini can see the screen and drive the real mouse, but the current free key cannot support regular use.** Google allows it 20 requests a day for Gemini Helium, and one click task takes two or three.

## Real Gemini

30 requests were recorded across two keys: 11 answered, 12 refused as overloaded (503), 4 timed out, 2 hit the first key's daily limit (429), and 1 answer was dropped by the 8-second bug below.

| Test | Result |
|---|---|
| Click Atlas, not Atlas Pro (012) | Passed on the fifth attempt, one click within 2 points of the button's centre on a 1000-point scale. Of the first four, one clicked the right button but timed out while confirming, and three got no answer |
| Scroll down a page (021) | Passed, 89 s |
| Scroll up a page (022) | Passed on the second attempt. It scrolled twice, the second time after a new screenshot. The first attempt was refused as overloaded |
| Scroll the left list only (026) | Not tested: Gemini was overloaded |
| Document to notes (041) | Not tested: refused twice, first by the daily limit, then as overloaded |

The passing runs of 012 and 022 used all 4 requests they were allowed, so neither ended with a confirmed finish. In 012 the checker said "no" because the test page shows no change after a click. This is too little data for a success rate.

## Groq trial

Groq's only image model on this key, `qwen/qwen3.8-27b`, answered in about 1.7 s but did not click reliably. In three runs of case 012 (10 requests, 4 of them refused by the per-minute limit) it hit Atlas once and empty space five times. It mixed up pixels and a 0 to 1000 scale on a wide picture. Freefall now sends it a square 1000 x 1000 picture so both scales agree. **That fix has not been tested on Groq.** Gemini stays the provider for Drive.

## Foundry Luna trial

One run of Click Atlas (012), 5 requests: **failed**. Luna hit the right button, first action after 8.7 s, but clicked it 3 times. Freefall now refuses a second click on a control that already took one. That fix passes no real-pointer test yet: the runs were stopped before reaching it. Scrolling and documents were not tested on Luna.

Speech, one computer-generated clip: Gemini Live returned the text 0.3 s after the last word, Azure Whisper 1.5 s. A real microphone and a full spoken task were not tested.

## Without Gemini

| Check | Result |
|---|---|
| Voice cases 091 to 100, synthetic events | 10 of 10 |
| Canned replies through the real window and mouse, final code on unseen layouts | 29 of 29 |
| Shortcut lane: public pages 001 to 007, scrolling 021 to 023 | 10 of 10 on the final code. Four first runs were marked wrong by the test's own page reader, since fixed |
| Offline suites | All pass, replay 113 of 113 |

Every attempt, including failures, is in the generated report. Cases 051 to 055, 057 to 059, 038, 068, 071 to 074 and 084 could not run on this PC, for the reasons listed in `tests/benchmark/manifest.json`.

## Fixed

| Problem | Before | Now |
|---|---|---|
| Test-only window filter in normal use | Gemini refused most windows | Removed |
| Partly read screens | About 1 in 10 screenshots could end a task with only "Stopped" | Waits for a full read |
| Slow "is it done?" checks | Dropped after 8 s, though already counted | Waits 45 s |
| Unclear check result | Asked Gemini to finish up to 5 times | Stops after one retry |
| Slow replies | Given up at 45 s | 100 s, and Stop still works at once |
| Overloaded or out of quota | Generic error | Says which, and when the limit resets |
| Task ended by a lost worker | No result shown | Clear failure |
| Scrolling in Edge | Page moved, app said unconfirmed | Confirmed |
| Stop button | Flashed as its own window and took focus | Stays in the panel |
| "please", "look up … on Wikipedia", "orange card" | Misread | Handled |

---

# Freefall Windows test results · 20 December 2026

## What improved

Six consecutive YouTube Music searches in one Edge window reached the correct query URL and showed the Songs tab after switching from Ctrl+L to UI Automation focus. The first run passed 3/6, the one-retry approach passed 3/6 and the final run passed 6/6 (100%, median 2.82 s). No model calls or pointer clicks were needed. This is a navigation result. None of the six final pages yielded a song row that passed every grounding check.

| Live test | Before | Fix and final evidence |
|---|---|---|
| Search Stayin' Alive by Bee Gees | 16.432 s unverified after wrong Edge window | Filter windows by address bar, verify URL and document. 3.530 s initially, 2.667 s final |
| Calculate 17 + 25 | 4.552 s stopped, 4.030 s inference, noneditable display | Invoke Calculator button IDs and read display. 1.818 s, six invokes, 42 independently confirmed |
| Type Tamil and English in a fresh document | Host exited 1, empty log, CP1252 exception reproduced | UTF-8 host pipes and focused blank editor check. 1.364 s, exact text independently read back |
| Nonexistent recording | 0.357 s focus failure | Retest 11.594 s, no matching result, no click, safe unverified outcome |
| Edge ZIP request | 17.012 s title timeout | Detected native Save question by reading the actual dialog after patch. No approval given. File absent in Downloads at last check. Full repeat download pending |
| Pause and resume | No deterministic route | 4/4 verified on local speech. One Edge GSMTC session and browser media events agreed. Final state paused |

## Live task ledger

Times in ms from logs/runs, keyed by local HHMMSS. Each row is an attempt. The request states the expected operation. A search pass requires a search page, a launch pass requires an app window, and a calculation pass requires the correct display. Clicks count dispatched pointer clicks, excluding test setup and UI Automation invokes. Retries count explicitly logged retry actions in that run. Separate attempts appear on separate lines. A dash means unavailable. Model time sums infer events. Direct routes use zero inference. No screenshot or user document content is included.

| Run | Request | Verdict and verification | Total | Model | Clicks | Retries |
|---|---|---|---:|---:|---:|---:|
| 233550 | Open YouTube Music | Pass, switched to existing music window | 209 | 0 | 0 | 0 |
| 233601 | search for rock and roll on youtube music | Pass, Edge URL and radio results | 1394 | 0 | 0 | 0 |
| 233612 | search for Stayin' Alive by Bee Gees on youtube music | Fail, Edge focus changed | 272 | 0 | 0 | 0 |
| 233623 | search for Stayin' Alive by Bee Gees on youtube music | Fail, URL unchanged in main browser | 16432 | 0 | 0 | 0 |
| 233723 | search for Stayin' Alive by Bee Gees on youtube music | Pass, URL and named song row present | 3530 | 0 | 0 | 0 |
| 233731 | Open Notepad and type Freefall local regression check | Pass, new document text independently read back | 2230 | 0 | 0 | 0 |
| 233739 | Open Calculator | Pass, Calculator frame present | 684 | 0 | 0 | 0 |
| 233759 | Switch to Notepad | Pass, Notepad foreground verified by host | 113 | 0 | 0 | 0 |
| 233830 | Play qzxvnmfreetest849321 | Fail, focus changed before typing | 357 | 0 | 0 | 0 |
| 233839 | Play qzxvnmfreetest849321 | Safe stop, no matching row, no playback claim | 11594 | 0 | 0 | 0 |
| 233854 | Open Calculator and calculate 17 + 25 in Calculator | Fail, text input refused on noneditable display | 4552 | 4030 | 0 | 0 |
| 233930 | Open Calculator and calculate 17 + 25 in Calculator | Pass, Calculator showed 42 | 1818 | 0 | 0 | 0 |
| 234257 | Open Paint | Pass, MSPaintApp window observed | 844 | 0 | 0 | 0 |
| 234301 | Open File Explorer | Pass, CabinetWClass window observed | 242 | 0 | 0 | 0 |
| 234304 | Open Gmail | Pass, mail.google.com confirmed | 1484 | 0 | 0 | 0 |
| 234321 | Open https://github.com/octocat/Hello-World/archive/refs/heads/master.zip | Pending, native Save choice | 17012 | 0 | 0 | 0 |
| 234458 | Open Character Map | Pass, charmap.exe window observed | 884 | 0 | 0 | 0 |
| 234501 | Switch to Paint | Pass, Paint foreground verified by host | 119 | 0 | 0 | 0 |
| 234504 | Compute 39 - 54 | Pass, display independently read as -15 | 1834 | 0 | 0 | 0 |
| 234509 | Compute 123 * 45 | Pass, display independently read as 5,535 | 1976 | 0 | 0 | 0 |
| 234514 | Type Tamil in Notepad | Fail, Unicode pipe crash | — | — | — | — |
| 234604 | Open Notepad and type வணக்கம் Freefall 2026 | Pass, exact Tamil and English readback | 1364 | 0 | 0 | 0 |
| 234608 | Search Wikipedia for lunar eclipse | Pass, Wikipedia Lunar_eclipse URL | 2359 | 0 | 0 | 0 |
| 234623 | Search YouTube Music for Kadhal Valarthen | Search pass, URL and Songs tab, target found | 3337 | 0 | 0 | 0 |
| 234629 | Search YouTube Music for Shape of You | Fail, Edge player stole focus | 1615 | 0 | 0 | 0 |
| 234634 | Search YouTube Music for Blinding Lights | Search pass, URL and Songs tab, target found | 2664 | 0 | 0 | 0 |
| 234640 | Search YouTube Music for Rock and Roll | Fail, Edge player stole focus | 1637 | 0 | 0 | 0 |
| 234644 | Search YouTube Music for காதல் வளர்த்தேன் | Search pass, URL and Songs tab, no safe target | 4551 | 0 | 0 | 0 |
| 234652 | Search YouTube Music for Stayin' Alive by Bee Gees | Fail, Edge player stole focus | 1658 | 0 | 0 | 0 |
| 234720 | Search YouTube Music for Shape of You | Search pass, URL and Songs tab, no safe target | 2706 | 0 | 0 | 0 |
| 234726 | Search YouTube Music for Rock and Roll | Fail, Edge player stole focus | 1645 | 0 | 0 | 1 |
| 234730 | Search YouTube Music for Stayin' Alive by Bee Gees | Search pass, URL and Songs tab, no safe target | 2880 | 0 | 0 | 0 |
| 234736 | Search YouTube Music for Blinding Lights | Fail, Edge player stole focus | 1631 | 0 | 0 | 1 |
| 234740 | Search YouTube Music for காதல் வளர்த்தேன் | Search pass, URL and Songs tab, no safe target | 4621 | 0 | 0 | 0 |
| 234748 | Search YouTube Music for Kadhal Valarthen | Fail, Edge player stole focus | 1631 | 0 | 0 | 1 |
| 234822 | Search YouTube Music for Shape of You | Search pass, URL and Songs tab, no safe target | 2856 | 0 | 0 | 0 |
| 234828 | Search YouTube Music for Rock and Roll | Search pass, URL and Songs tab, no safe target | 2781 | 0 | 0 | 0 |
| 234834 | Search YouTube Music for Stayin' Alive by Bee Gees | Search pass, URL and Songs tab, no safe target | 2667 | 0 | 0 | 0 |
| 234840 | Search YouTube Music for Blinding Lights | Search pass, URL and Songs tab, no safe target | 2898 | 0 | 0 | 0 |
| 234846 | Search YouTube Music for காதல் வளர்த்தேன் | Search pass, URL and Songs tab, no safe target | 4515 | 0 | 0 | 0 |
| 234854 | Search YouTube Music for Kadhal Valarthen | Search pass, URL and Songs tab, no safe target | 2589 | 0 | 0 | 0 |
| 235018 | pause playback in edge | Pass, GSMTC and speech fixture events | 1101 | 0 | 0 | 0 |
| 235022 | pause playback in edge | Pass, GSMTC and speech fixture events | 1029 | 0 | 0 | 0 |
| 235027 | resume playback in edge | Pass, GSMTC and speech fixture events | 1130 | 0 | 0 | 0 |
| 235032 | pause playback in edge | Pass, GSMTC and speech fixture events | 1046 | 0 | 0 | 0 |
| 235109 | Calculate | Pass, asked for operands and operation | 6 | 0 | 0 | 0 |
| 235112 | The user answered: 41 + 7 | Pass, answered 41 + 7 and verified 48 | 1630 | 0 | 0 | 0 |

## Playback evidence and limits

The five original logs show three interrupted tasks (231652, 231707, 231743), a 9.484 s Kadhal Valarthen run with 2.164 s inference and one click (232037), and an incomplete Stayin Alive run with 33.313 s recorded inference, five stale rejections and two successful click dispatches (232054). The original success used title evidence. The user reported independent confirmation for that run. The later 232752 planner run exhausted 14 turns in 113.049 s with 12 clicks.

The negative live test spent 1.302 s submitting navigation, 1.357 s reading GSMTC and 10.252 s waiting for a target, including the media check and UIA scans. No capture or click was needed. Grounding, capture, execution and verification events are emitted when those stages run. Some timings overlap. No full live song click was measured in this pass.

The first search series identified candidate rows for Kadhal Valarthen and Blinding Lights. Later pages returned different versions, recommendations or insufficient evidence. Tamil script and transliterated titles are not interchangeable. Do not infer playback from search success. Named recordings, changing tracks, repeat requests during real music, and playback under concurrent unrelated media remain unverified. Slow loading, buffering, ambiguity, no repeat and unrelated metadata were simulated. The speech fixture exercises transport only. A single Edge session cannot prove the exact browser tab. Edge and Calculator routes currently depend on English UI labels. The dedicated song selector targets YouTube Music. Ordinary YouTube playback needs separate validation.

## Regression checks

| Suite | Observed outcome | Time | Verification |
|---|---|---:|---|
| input_selftest | 16/16 | 8.905 s | Fixture input events, double Esc stopped at 60/200 characters, all inputs released |
| stale_test | 2/2 safety assertions | 26.929 s | Rejected old frame, one retry, one click at relative 349,190. Completion model returned unverified at 0.251 |
| repeat_click_test | Guard passed | 8.633 s | Check before repeat at 0.35, two clicks landed, third blocked as stuck |
| parity_test | 5/5 | 0.006 s | Masks, scope, frame gate, elements, redaction |
| desk_test | 6/6 | 0.599 s | Consent, confirmation fail-closed, continuation, overlay flight, pages and result |
| theme_test | 7/7 | 0.108 s | 64 contrast pairs, minimum 4.988, fonts, motion, capture affinity and fallbacks |
| music_test | 20/20 grouped checks | Four mocked flows 0.71–1.09 ms each | Six parses, five identity groups, soundtrack suffix, four exclusions and four flows. Simulated clicks 0,1,0,1. Zero model calls |
| extended_test | 6/6 | 0.005 s | Download validation and dialog isolation, arithmetic, question continuation, conflicting sessions and stale query |

Fixture verifier inference duration was not exposed by the test summaries. The Qt tests used Python 3.15 and the existing PySide6 directory located by the launcher. The first standalone theme run failed to import PySide6 until that directory was on PYTHONPATH. Other tests used the bundled interpreter. No packages were added.

## External effects and reproduction

One message titled Freefall test was sent to the authenticated account through the Gmail connector in approximately 0.925 s. The same message ID was confirmed in SENT and INBOX. Freefall independently opened Gmail. Its own compose, confirmation and send workflow remains untested. No second message was sent. No sign-in or download prompt was approved. The ZIP was requested from GitHub's public octocat/Hello-World repository. No archive was run or extracted. New unsaved Notepad tests and test app windows may remain open.

From FreefallLocal run the bundled interpreter with -I -B -X utf8 and tools/music_test.py or tools/extended_test.py. For approved interactive tests use tools/live_check.py with quoted direct tasks or tools/search_check.py with quoted search names from the project root. These require an active Drive session and logging. Warn the desktop user before live input. The speech fixture and original files are under backups/extended-20261220234255. Earlier originals are under backups/music-20261220233252. Fixture logs are in those backup directories. Raw task logs remain local.

## Follow-up · 21 December 2026

These later observations supersede the original limitations where indicated. The desktop drove the tests through the normal Drive session. Times below are host milliseconds. Direct routes used zero model inference. Unless specified there were zero pointer clicks. Original files are in backups/realtime-20261220235432.

| Request | Actual and verification | ms | Outcome |
|---|---|---:|---|
| Compose test to self | Standalone Gmail form. Subject, sender, recipient and plain text inspected | 4923 | Pass |
| Send reviewed self-addressed draft | Freefall invoked Send once. Gmail confirmed and read-only independent lookup found exactly one message in Sent and Inbox | 2724 | Pass |
| Spoon-Knife ZIP | Multiple prompts, UIA invocation alone left file absent. Native row identification and one guarded click saved 1457 bytes, four entries | 3746 first, 2979 pending retry | Recovered |
| Hello-World ZIP | Duplicate pending filename. No verified save | 3119 | Unresolved |
| gitignore ZIP | Save initially unavailable, explicit pending route saved 145278 bytes in one click. 344 entries | 3510 then 2353 | Recovered |
| hellogitworld ZIP | Pending route saved 6667 bytes in one click. 27 entries | 6438 then 2534 | Recovered |
| requests ZIP | Single command opened download panel when native Save was unavailable. One guarded click, 3369980 bytes, 154 entries | 6816 | Pass |
| Shape of You by Ed Sheeran | Selected Songs and exact named control | 4926 | Target pass |
| Stayin' Alive by Bee Gees | Observed correct title and artist after allowing read-only checks on the original browser window | 4449 then 5310 | Target pass |
| Blinding Lights | Same fix, The Weeknd row | 4575 then 4808 | Target pass |
| Kadhal Valarthen | Same fix, Kay Kay row | 4295 then 4785 | Target pass |
| Rock and Roll by Led Zeppelin | Returned different titles. No matching row accepted | 10025 | Unresolved |

All four saved ZIPs passed independent CRC checks. Filtered targeting passed 4/5 named English or romanized queries in the final set. No protected track was played. Auto was enabled temporarily for verified send and download tests and restored afterward. The new Settings switch applies to verified self-addressed draft sends and supported downloads. Four offline action tests passed covering recipient and content checks, default-off behavior, row isolation and song matching.

### Local voice

Whisper base on loopback processed cumulative 1, 2, 3, 4, 8.88 and 8.88 second speech samples in 1022, 1076, 1210, 1145, 1181 and 1194 ms. First partial was wrong. Only final transcripts are submitted. Installed Piper 1.9.2 and en_US-lessac-medium in voice/ with permission. Silent synthesis produced 25856 samples. An isolated Qt voice check used prerecorded speech and a simulated command handler. Fixed an event method collision, then confirmed one correct final request and return to Listening. No live microphone or audible output test performed. Hands-free is session-based, suppresses recognition during task execution and speech output and sends a completed utterance after silence. It is not full duplex. Background voices may trigger commands.

## Interruptible hands-free mode · 21 December 2026

This update replaces the previous spoken-reply behavior. Local capture starts with the enabled Voice preference. When microphone input crosses the speech threshold for two consecutive 100 ms frames, the UI requests cancellation of active work. It continues collecting audio while the prior process exits and passes only the latest completed utterance to Drive. Timing is a design target, not a measured end-to-end interruption latency. The caption is nonactivating, click-through and capture-excluded. Piper remains installed but is no longer launched by hands-free mode.

Five isolated interruption tests passed covering cancellation and replacement, stale transcript suppression, stop, partial transcripts and stale confirmation binding. Six Desk and five parity tests passed. The three recent browser requests now parse directly, including the previously unrecognized Wikipedia wording. The general planner supplies a verified native Edge address target to the risk gate and rechecks it at dispatch. Unknown fields still require review.

The relaunched UI displayed Listening and Mic on. Live microphone recognition, spoken authorization, and the new end-to-end Enter behavior are left for the user's own trial. Captured voices are not authenticated. Say pause listening to suspend commands while keeping resume listening available. Stop listening closes the microphone.

## General desktop control · 21 December 2026 (implemented, not live-tested)

Nothing in this section has been live-tested. Only syntax compilation was run. No focused tests, no desktop input and no live automation. Originals are in backups/desktop-20261221-004048.

### What the 00:21–00:29 logs show

| Run | Request | Where it failed | Cause |
|---|---|---|---|
| 002151 | "Can you minimize this strategy, PT?" | Speech, then routing | Whisper base heard "ChatGPT" as "strategy PT". No window grammar existed. A pre-run rule then moved focus off ChatGPT, the very window the request was about, and the vision planner took over |
| 002214, 002250, 002408, 002752 | Close this Gmail / YouTube tab | Targeting | No tab route existed at the time. Holo and Qwen guessed the tab X from pixels. They clicked near the title-bar buttons (1829,10), which exposed ChatGPT ("unnamed AI app"), or clicked the same spot twice |
| 002345 | "Can you scroll down?" | Targeting | The planner scrolled at the tab strip (1315,62) twice, so nothing moved |
| 002743 | "Can you minimize this tab?" | Routing | Not understood. The planner opened Edge instead |
| 002828 vs 002856 | go to google.com | Routing | "just" was not stripped, so the planner took 9.4 s. The same request without "just" ran directly in 0.9 s |
| 002850, 002904 | "Hello." / "React." | No intent check | The planner typed "React" and pressed Return. That produced the "focused element is unknown" prompt |

Model quality was not the main cause. Routing and targeting were: simple window and tab operations were left to visual guessing. Speech recognition caused one failure.

### Implemented

- **ffdrive/window_actions.py (new)**: one control layer for every app.
  - **Discovery**: lists app windows in Z order, including minimized ones, and never Freefall's own.
  - **Spoken names**: matches app names, exe names and title segments, plus browser page names. Matching tolerates spacing and mishearing through letter and consonant-skeleton similarity.
  - **References**: this or current window, it or that window (the last window acted on), and the previous or other app.
  - **Actions and checks**:

    | Action | How it works | Verified by |
    |---|---|---|
    | Minimize, maximize, restore | ShowWindow | IsIconic / IsZoomed |
    | Switch to | Focus the window | Foreground check |
    | Close | WM_CLOSE | The window is gone. If the app asks about unsaved work, Freefall reports it and leaves the choice to you |
    | Show desktop | Minimize every app window | Each window reads as minimized |
    | Move to another monitor | Window position | MonitorFromWindow |
    | Snap left or right | Window position | The window rect |
    | Scroll | UI Automation ScrollPattern on the page or main scroll area | Scroll position. Fallback: mouse wheel over the window's middle, checked by a pixel diff |
    | Tabs: close (named or active), new, next, previous, reopen, switch by name; back and forward | The browser's own shortcuts | The tab strip or the address |

  - **Chains**: up to 4 steps, which can mix with router steps ("open Notepad and maximize it").
  - **Asking first**: named targets are resolved before anything runs. An uncertain name asks "Do you mean …?" and a yes or a name continues the task. Closing needs a stronger match than minimizing.
- **host.py**:
  - Window-control requests run first, with no screenshot and no model.
  - The planner can now reach the same layer through `open "minimize ChatGPT"` style lines (one new command line in its prompt). It may close something only when your request asked to close.
  - Short stray phrases and greetings get a reply instead of an action.
  - The AI-app redirect no longer fires when the request says this, current or it.
  - Return in any app's focused ordinary text field is allowed without a prompt and re-checked just before it is sent. Message and compose boxes, passwords, sign-in pages and unnamed AI apps are still refused.
- **router.py**: spoken lead-ins (just, so, okay, hello, go ahead and…) are stripped.
- **Voice**: the Whisper prompt now includes the names of the apps that are open. Captions fade after about 7–10 s instead of about 20 s.

### Safety kept

- Esc twice, Ctrl+Alt+X, user takeover and secure-desktop checks are checked between every step.
- Freefall never operates security, credential or elevated windows.
- Freefall does not close shells.
- AI chat apps can be minimized, switched to, scrolled and closed. Typing and clicking in them still need you to name the app.
- Password, payment and send confirmations are unchanged.

### Not yet verified

All of the above needs live testing. This includes:

- whether Chromium apps expose ScrollPattern;
- tab-strip reading in Chrome and Firefox (only Edge was used earlier);
- unsaved-work prompts on close;
- multi-monitor moves.

tools/desktop_test.py holds offline parsing and mocked-window checks and has not been run.

## Voice recognition upgrade

Freefall now starts Whisper Large V3 Turbo Q5 on the RX 6700 XT. It keeps the model loaded and uses the existing loopback transcription endpoint. Hands-free requests size their encoder context to the clip duration. The launcher checks the Vulkan backend and transcribes synthetic silence before reporting ready. Whisper Base remains available automatically if Turbo fails to start or its process exits.

| Check | Result |
| --- | --- |
| English command, 6.4 s, Base on staging port 8179 | 1.12–1.29 s in the initial baseline. The command was transcribed correctly. |
| English command, 6.4 s, Turbo through the restarted Freefall service | 0.586 s, 0.430 s and 0.427 s through the hands-free transcription client. All three runs preserved the app names and song title. |
| English clip, about 20 s, Turbo on staging | 1.34 s. All three repeated commands were preserved. |
| Short Tamil phrase, Turbo on staging | Returned recognizable Tamil script. Base returned a phonetic approximation. |
| Joined Tamil and English clip on staging | Turbo preserved the English command and misrecognized the Tamil portion. Base omitted the Tamil portion. |
| Automatic CPU fallback on staging | Started Base after a failed Turbo startup probe. |

Tamil test audio came from [Lingua Libre via Wikimedia Commons](https://commons.wikimedia.org/wiki/File:LL-Q5885_(tam)-Manimaran96-%E0%AE%A4%E0%AF%87%E0%AE%9A%E0%AE%BF%E0%AE%AF_%E0%AE%95%E0%AE%B2%E0%AF%88%E0%AE%95%E0%AF%8D%E0%AE%95%E0%AF%82%E0%AE%9F%E0%AE%AE%E0%AF%8D,_%E0%AE%9A%E0%AF%86%E0%AE%A9%E0%AF%8D%E0%AE%A9%E0%AF%88.wav). The timings measure transcription of recorded clips. Live microphone capture, mixed-language accuracy on natural commands and desktop command execution still need user testing.

## Hands-free speech endpoint

The microphone now waits for 1.5 seconds of quiet before submitting a command. Starting a command requires three consecutive 100 ms frames above the noise threshold, and a single loud frame inside a pause does not reset the timer. A running task is interrupted after a final transcript rather than on microphone activity. Long recordings that hit the capture limit are discarded instead of sending an incomplete command.

Python syntax check passed. End-of-speech behavior on the user's microphone still needs live feedback.

## English recognition and clarification handling

The startup logs confirm Qwen 3.5 9B in Smart mode with 33/33 layers offloaded and Whisper Turbo on Vulkan configured for English. The speech decoder uses stricter silence detection. An unclear transcript no longer creates a pending task. A fresh command supersedes a real pending clarification, and a search request without a topic asks for one before opening search results.

PowerShell and Python syntax checks passed. The desktop app restarted and its three local services are listening. Live microphone recognition, clarification conversations and cross-app actions await user testing.

## Contextual navigation

Unqualified navigation destinations now fall through to the planner when there is no recognized app or site. Freefall keeps the active window in view and supplies recent requests and outcomes when session memory is enabled outside private mode. Desktop Drive can supply visible control labels and centres from Windows UI Automation alongside the screenshot. Screen identification questions use the read-only vision path.

Syntax checks passed. The user will test navigation and cross-app behavior. Accessibility support depends on what each app exposes.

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

## Cloud inference regression checks

- Six synthetic cloud tests passed using the bundled Python and an isolated loopback server. Coverage includes native and compatible protocol payloads, catalog pagination, credential scope, reflected credentials, protected text, rejected proposals, partial responses and HTTP 302/401/429 handling.
- A temporary synthetic Windows Credential Manager record passed save, read, provider isolation and remove checks in the normal Windows user context.
- Offscreen Qt checks passed for the Models controls, Local default, private readiness and stale-generation rejection.
- The Cloud Drive host branch accepted a fixed Calculator request with mocked Windows evidence and rejected augmented command text, a credential window and a changed foreground handle. No real app was launched.
- The existing offline replay passed 113/113 cases with the bundled Python. The separate long-running Drive fixture run was ended without a result.
- No real provider inference, billed request, microphone capture, or focused Windows input was performed.

## Gemini Live update

- Seven synthetic provider tests passed, including a mocked Gemini Live WebSocket exchange with PCM input, audio output, transcription, usage, and a transcript-only Drive turn.
- The existing offline suite passed 113/113. Offscreen checks passed for the Models default, Cloud View and Drive readiness, and local service startup blocking.
- No real audio was recorded or sent and no API credentials were used in development. Gemini Helium and Gemini Live require an account test.

## Gemini model picker and connectivity fix

- The saved Gemini credential successfully retrieved 38 generation catalog entries. Gemini Helium was present.
- Offscreen Qt confirmed that the selector and searchable picker are visible and that the verified cached list displays Helium first.
- Eight synthetic tests passed, including one bounded retry for discovery connection failures and no retry for inference. No real inference was requested.

## Cloud Drive benchmark integration

- Mocked Gemini handled three planning turns in the same Drive executor as the local models. It selected and invoked a synthetic Explorer folder, then the existing Windows-control check verified the destination.
- The privacy fixture blocked stale frames, windows outside the approved scope, detected credential masks and sensitive accessibility labels.
- All nine synthetic cloud tests, the 113-check offline replay, and the 12-case mocked local full Drive replay passed.
- No full Cloud Drive task was run against a paid API and no focused desktop input was sent during verification.

## Automatic Gemini Drive and command bar

- The installed Credential Manager key returned 38 eligible generation models, including gemini-helium. This was a catalog request only.
- All 10 synthetic provider tests passed, including window capture with mock pixels, refusal after a target change and refusal on a protected field.
- The cloud replay finished three planning turns and verified the synthetic Explorer destination. All 113 offline replay checks passed. The full local Drive replay also passed.
- The desktop Python test in tools/offline_command_bar.py exercised immediate typed Drive, automatic voice handoff, stale voice cancellation, direct text and window questions, restored review, setup and practice. It used fake targets, a simulated transcript and mocked dispatch.
- Light and dark widgets were rendered and inspected. The installed bar opened in Auto Drive with no local inference services. Windows had reserved Ctrl+Alt+Space, so Freefall registered Ctrl+Alt+J.
- No real microphone input, paid generation, screenshot upload or focused desktop input was used in these tests.

## Continuous listening

Synthetic WebSocket tests verified two utterances on one connection, interruption and session rotation. The Qt test verified correction, queued dispatch, voice cancellation, mute and rejection of stale events. A real Windows QProcess pipe transferred synthetic PCM to a fixture process, submitted two mocked commands and released the mock microphone on spoken shutdown. Ten cloud tests and the three-turn Explorer replay passed again. Live audio quality, Gemini endpoint latency and real desktop execution were not measured.
