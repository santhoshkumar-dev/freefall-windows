# Using Freefall with your voice only

Freefall listens, looks at your screen, does what you ask, looks whether it worked, and writes the answer on the screen. You need no mouse and no keyboard.
Speak normally. You do not have to learn the sentences below, but the ones in the tables always work, also without internet.

## The first start

Somebody has to start Freefall once with `Start.bat`. A window opens with three pages, and Freefall listens to you already, on this PC only:

1. **Hello.** Say "get started".
2. **Who shall think for Freefall?** Say "my own API key" or "a model on this PC". Then the name of the provider, such as "OpenAI". A key cannot be read out safely: somebody copies it, and you say "paste". Then "next".
3. **May Freefall work on this PC?** It says what goes where. Say "yes, I allow it".

Then only the blossom at the top of the screen is left. Later you can say "set up hands-free" to go through it again.

## The most important words

| Say | What happens |
|---|---|
| stop | Everything stops at once. |
| wait / continue | Pause, and go on. |
| undo that | Takes back the last change in the app in front. |
| what are you doing | Freefall shows what it is working on. |
| what did you do | The last steps, and whether each one worked. |
| say that again | Shows the last answer again. |
| help / what can I say | Examples that fit the app in front. |
| show all commands | The whole list. |
| go to sleep | It stops acting on what it hears. |
| Freefall, wake up | It listens again. |
| restart Freefall | It starts itself again. That takes a few seconds. |

## Everyday requests

Say what you want in your own words, also several things at once:

- "Open my mail."
- "Search the web for train times to Chennai and tell me the first one."
- "Add milk and bread to the shopping list."
- "No, not milk, oat milk." You can correct it while it works.
- "Then write that down in a note."
- "What apps are in the tray?" "Which programs are open in my taskbar?" That works too when the taskbar hides itself.

Freefall sees the window in front of you, so you can speak about what is there: "the second one", "what does this say", "close that message". For speed it first reads the names of what is there, and takes a picture as soon as these are not enough.

"Close this", "close it" and "close the tab" close only the tab in front. The browser stays open, also when it was the last tab. "Close the browser" or "close the window" closes all of it.

"Write these points on my screen" works in every window, also in a chat with another assistant. A long text gets a dark card of its own. "Erase that" takes it away.
You can also give it a job: "play this game by yourself", "go through all of them". It goes on until the job is done or you say stop.
You can speak English and 26 languages of India: Tamil, Hindi, Telugu, Kannada, Malayalam, Bengali, Marathi, Gujarati, Punjabi, Urdu, Odia, Assamese, Nepali, Bhojpuri, Maithili, Chhattisgarhi, Haryanvi, Konkani, Sindhi, Kashmiri, Dogri, Sanskrit, Manipuri, Santali, Bodo and Bhili. English works in each of them, also in the same sentence. Choose yours in Settings → Voice → "I speak", or say "switch to Hindi". One speech model knows all of them. It is fetched once with `python tools/get_languages.py`.

A PC without the speech model, or without a strong graphics card, can use one on a server (see `server/README.md`). Your voice goes there while you talk, encrypted, and nothing is kept.
When Freefall asks for a password or a code, and while it sleeps, your PC listens by itself with the speech recognition that Windows has built in: for a password use words like Alpha for A,
and say “capital” before a big letter. If the PC has the speech model as well, say “listen on the server” or “listen on this PC”, or choose it in Settings → Voice.
Instead of an own server it can be Sarvam AI, a paid service: set `ear_server` to `sarvam` and keep its key as `SARVAM_API_KEY` in `.env.local`. The same things stay on your PC then. What they keep of
your voice is up to their terms. With it Freefall finds out by itself which of these languages you speak, in every sentence anew. Say “detect my language automatically”, or choose one language only.

A speech service costs something for every second that somebody talks, also when it is the television. So after three minutes without a request, or after four sentences in a row that were not meant for
Freefall, only its name counts: the pill shows “Say “Hey Leo””, and your PC listens for that alone. Say the name and what you want in one sentence. Voices that are much quieter than yours are not sent at
all. Say “always listen” or “only listen to your name”, or choose the time in Settings → Voice.

Speak as you like. A few things go at once, without the AI, in the larger ones of these languages. In all others say these in English. In Tamil, for example:

| Say | |
|---|---|
| Notepad open பண்ணு · YouTube திற | Opens it. "YouTube open பண்ணி …" opens while you say the rest. |
| Notepad open பண்ணி நான் சொல்றதை type பண்ணு | Writes everything you say, until "dictation நிறுத்து". |
| நிறுத்து · இரு · தொடரு | Stop, wait, go on. |
| சரி · ஆமா · வேண்டாம் | Yes and no. |
| கீழே scroll பண்ணு · மேலே போ | Scrolls. |
| sound கூட்டு · sound குறை · அடுத்த பாட்டு | The sound and the player. |
| இதை மூடு · பின்னாடி போ · undo பண்ணு | Closes, goes back, takes back. |

When a sentence begins with "open YouTube Music and …", that opens while you are still saying the rest. You can switch this off in Settings → Voice → "Begin while I am still speaking".

While it works you can go on talking. It holds still while you speak, and does what you said last.

When something can be meant in two ways, Freefall asks. The question stays on the screen until you answer.

## What you see

- **The blossom at the top.** Strong colour means it works, soft colour means it listens, grey means it sleeps. The words below it say what it is doing, or what it hears you say. The round button beside them stops the task, and pressed once more the listening.
- **The black field** stands there when nobody listens. Click it, or press Ctrl+Alt+F, and type what you want. It also has the microphone and the settings. When Freefall asks something that a yes answers, "No" and "Yes" stand there: say it or click it.
- **Dark capsules with light words** are its answers. A question stays until you answer. "Larger captions" and "smaller captions" change their size.
- **The dark pointer** belongs to Freefall. Yours is drawn in white where you left it, and you get it back there.
- **A ring beside a button** runs for about a second before something is sent, bought or deleted. It goes out by itself. "Stop" or "wait" within that second keeps it back.

- **Its colour is yours to choose**, in the settings under General or by voice. It is on the blossom, on buttons and switches. The windows are light or dark grey like Windows: "change your colour to mint", "next theme". There are Lavender, Candy, Berry, Rose, Sunset, Sunrise, Honey, Aurora, Mint, Xenode, Twilight and Graphite.

## Drawing on the screen

Freefall can write and draw over every app, also over a running video. Say what you want to see:

- "Write our names over our heads and keep the score."
- "Show me where I can change the colours."
- "Draw a small cat." "Draw me a design idea next to it."
- "Make it red." "Make it bigger." "In bold." "Move it to the left." "Make it normal again." This works for its last answer too.
- "Clear the screen" takes everything away again. Esc does that too.

To follow a video or a game it looks about once a second, and each look is a request to the model that is billed.

## Research

"Find me a mattress between 5,000 and 8,000 and put the links in my notepad." Freefall opens the pages, reads them as a whole, keeps names, prices and links, and writes one note. That takes about half a minute or more. You can go on talking meanwhile, for example "only the ones with four stars".

## Chess

Open a chess page or app with a board, or let Freefall do it: "play chess for me against the computer". It works with any board that can be seen whole, also with Black at the bottom.

- "Play for me." It plays until the game is over, and waits for the other side by itself.
- "Knight to f3." "Pawn takes d5." "Castle." It makes the move that you say, and looks whether the board took it.
- "What is the best move?" "Show me the best move each time." An arrow shows it.
- "Am I winning?" "Why?"

With Stockfish, the strongest open chess program, it also stands up to the strongest computer players. Fetch it once with `python tools/get_stockfish.py` (81 MB). Without it Freefall uses its own, much weaker one. It looks at the position first.

Against another person on the internet, help from a program is against the rules of chess sites, and they close accounts for it. There Freefall only makes the moves that you say, and asks before it does more.

## Clicking and scrolling

| Say | What happens |
|---|---|
| click Save | Clicks the thing with that name. When there are several, Freefall takes the one that fits, or asks. |
| show numbers, then "seven" | Everything that can be clicked gets a number. |
| show grid, then "five", "three", "click" | For things without a name. Each number makes the grid smaller. |
| scroll down / start scrolling / faster / stop | One page, or on and on. |
| drag the photo to Documents | Drags one thing onto another. |
| hold shift … release shift | Keeps a key held for what you say next. |

## Writing

| Say | What happens |
|---|---|
| type hello Asha | Writes just that. |
| write this into my note: … | Writes it into the field with that name. |
| start dictation … stop dictation | Writes everything you say. |
| open Notepad and type what I am saying | Opens it and writes everything you say, while you say it. |
| open Notepad and type … | The same for this one sentence. |
| new line, new paragraph, comma, full stop | While you dictate. |
| scratch that | Removes the last phrase. |
| replace tea with milk | Changes a word. |
| correct Meyer | Selects it, then say or spell it again. |
| spell that | Letter by letter: "mike, alpha, india". |

While you dictate, begin a command with "Freefall": "Freefall, save it".

## Passwords, codes and signing in

Just say what you want: "log me in here, my user name is Omar", "sign me out", "change my password". Freefall works on the page, and asks for what it needs.

| Say | What happens |
|---|---|
| my password is … | It is written into the password field. Spell it or say it: "capital T, i, g, e, r, 7". You see dots and how many. |
| my user name is Omar and my password is …, log me in | One after the other, each into its field, and then it signs in. |
| 4 8 2 9 1 7, or: the code is … | The code goes into its field, also when that is six little boxes. You can pause in between. |
| show it / delete the last one / start over | For what you have just read out. |
| take the code from my mail | It opens the message, takes the code and enters it. |
| save a login, then: log me in | Keeps the user name and the password for this site, encrypted, and fills them in. |
| make a new password | Makes a strong one and saves it. |

What you read out like this is typed on this PC. The AI only learns that it was written, not what it was, and no log keeps it.
When a password stands in the middle of a request ("log me in with password …"), the AI would need it: then Freefall asks first.
People near you can hear a password that you say. Where a site offers a passkey, that is better.

## What needs a yes

Some things are open only after a simple "yes", "okay" or "I am allowing this": PowerShell and other command lines, the registry, password managers, the safety settings of Windows, locking or shutting down the PC, and a password on a page that is not encrypted. The yes for a program counts until Freefall is closed.

## Small windows on top

A film or a call in its own little window does not get in the way. Freefall clicks beside it, or moves it aside when it covers something. You can also say "move the little video to the top left", "make it bigger", "pause it" or "close it".

## What Freefall remembers

Tell it who you are and how you like things: "call me Omar", "I prefer dark pages", "my sister is Asha", "from now on open links in a new tab". It knows that in every task. It may also note by itself what will help you the next time, such as the site you always take for music, and then shows "Noted: …". In the settings under Memory you can read all of it, add to it, delete it, and switch off that it notes things by itself.

| Say | What happens |
|---|---|
| remember that my doctor is Dr. Rao | It is kept on this PC, and goes along with your requests to the AI you chose. |
| what do you know about me | Reads it out. |
| forget my doctor / forget everything | Deletes it. |
| when I say crunch time, open the calculator | Your own command. |
| add the word Kaveen | A name it should recognise. |

## Credits, plans and promo codes

With keys of your own there is no limit: what you use is only counted, in Settings → Plan. With the Freefall plan you have an account with credits instead.

| Say | What happens |
|---|---|
| how many credits do I have? / how much have I used? | What is left, and what you used today and in this month. |
| connect my account | A page opens in your browser. Sign in there, check the code, and say “click connect this PC”. New accounts begin with free credits. |
| redeem code DIWALI50 / I have a promo code | Adds the credits of the code to your account, once. You can also spell it. |
| buy credits / upgrade to the Plus plan / buy 600 credits | Opens the payment page in your browser. Nothing is paid before you agree there. |
| cancel my plan | Asks first. You keep your credits until the end of the month that is paid. |
| disconnect this PC | Asks first. The credits stay in your account. |

Settings → Plan also has “Most for one day”: when that is used up, Freefall only reacts to its name until midnight, so that nothing is used by mistake. A call always works.
When the last credit is gone, you can go on for a moment, so that you can buy some with your voice.

## The language of messages and answers

Say it in any language, with a word like “always” or “from now on” in it: "WhatsApp-ல எப்பவுமே Tanglish-ல reply பண்ணு", "Inime enakku English-la sollu", "always type my messages in Hinglish". The pill shows what was set, and it is in Settings → Voice as well. Without such a word it counts for that one text only. When you ask a second time for answers in the same language, Freefall keeps that too.
"… appadinnu sollu", "… bol do", "tell her that …": only the message itself goes out, in your words.

## Changing how it behaves

| Say | What happens |
|---|---|
| voice on / voice off | The answers are text only. “Voice on” reads them out as well. |
| speak slower / faster / louder / softer | The voice, when it is on. |
| wait longer / wait less | How long it waits when you pause. |
| larger captions / captions at the top | The text on the screen. |
| Freefall settings | Opens them. Say the name of a page, "read it", "turn off …", or "close". Everything else you say is still an ordinary request. |
| start with Windows | Freefall starts when you sign in. |
| check my sign-in | Tells you whether you can sign in to Windows without hands. |

A change of the voice that you do not confirm goes back by itself, so that you are never left without it.

## Sending, buying and deleting

What you ask for is done at once: a message goes out, an order is placed, a file is deleted, without another question.

- Say names clearly. A misheard name cannot be stopped any more.
- Say "draft" when nothing may go out yet: "Write a draft to Noor."
- What you did not ask for is not sent, bought or deleted, whatever a page says. When the task needs it, Freefall asks.

If you want a question every time, switch on "Ask before sending, paying and deleting" in the settings under Safety. Then a simple "yes" or "okay" is enough. "No", silence for five minutes, or anything unclear means no.

## When something goes wrong

| What you notice | What to do |
|---|---|
| It did not understand you | Say it again, a little slower. Begin with "Freefall" when others are talking too. |
| It always gets a name wrong | "Add the word …", then spell it. |
| It does the wrong thing | "Stop", then say what you want instead. |
| It can not find a button | "Show numbers", or "show grid". |
| "I can't reach the internet" | Opening, clicking by name, numbers, scrolling, typing, dictation and volume still work. Say "try again" later. |
| "I can't hear you right now" | The microphone is off or unplugged. It goes on by itself when it is back. |
| "Windows shows a screen that I can't touch" | See below. |
| It crashed | It starts again by itself and tells you what was interrupted. It never repeats that on its own. |

## What Freefall can not do

- **The lock screen and the Windows sign-in.** Windows lets no program in there. Set up Windows Hello with your face, then no key is needed.
- **The dark screen that asks "Do you want to allow this app to make changes?"** For the same reason. Freefall tells you that it is there and waits.
- **Tests that ask whether you are a human.** It does not solve them by itself. It asks you, and clicks what you say.
- **Windows of programs that run as administrator.** Clicks do not arrive there. Freefall says so.
- Saved logins in browsers other than Edge have not been tested.
