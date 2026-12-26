# Privacy

You choose who thinks for Freefall: a provider with your own key, or a model on your own PC. Nothing is sent before you have agreed to that, once for each provider.

| What | Where it goes |
|---|---|
| Your voice | It stays on this PC. A speech model on your graphics card writes down what you say, and the sound is not saved. |
| Your voice, when a speech service listens | Only when you chose that in the settings, or with the Freefall plan on a PC without a speech model. The sound of what is said goes there while you talk, encrypted, and the words come back: to Sarvam AI in India, or to your own server. Passwords and codes that Freefall asks for, and everything that is said while it sleeps or waits for its name, stay on this PC. |
| With the Freefall plan | Your words, the picture of the window and your voice go through our server to the same services. Nothing of it is kept or logged there, only how much it was: seconds, number of questions, credits. Your account has your name, your e-mail address, the name of your PC, and a fingerprint of it, so that the free credits are given only once. |
| Paying | On a page of Razorpay in your browser. Freefall never sees a card number, and none is on this PC. |
| What you ask for | Your words and the names of what is on the window in front go to the AI you chose, again after each action until the task is done. A picture of that window goes along when the names say too little, when your words are about how something looks, or when the AI asks for it. So whatever you can see in that window can be sent, also a private chat or document. Fixed commands such as "stop", "scroll down", "show numbers" and dictation are not sent. |
| With a model on this PC | The same goes only to that model, on this PC or in your home network. |
| Your microphone | Listened to on this PC only. While something plays, Windows takes the sound of the speakers out of it, also on this PC. Nothing of it is recorded. |
| Other open windows | The names of the apps that are open. The titles of their windows only for an app that has several of them, so that the AI can choose the right one. When you name a window by its title, that is looked up on this PC. |
| Passwords, codes and letters that you read out | They are typed on this PC. They are not sent and not logged. The AI learns only that something was written. A password shows as dots, a code as it is. |
| A password in the middle of a request | The AI would need it. Freefall asks before it sends that. |
| Pages for signing in | The AI sees them like any other page, so that it can sign you in and out. Password fields are painted black in the picture, and what is in them is never read. Of the other fields on such a page it learns only whether something is in them. |
| Passwords, keys, card numbers and codes that stand on the screen | They are masked in the text and painted black in the picture, where Freefall recognises them: behind "password:", beside such a word, or by their form. That can miss something. |
| Password managers, command lines, safety settings | Closed until you say yes. Then they are treated like any other window until Freefall is closed. |
| Windows of administrators, the lock screen, questions of Windows for permission | Never. Windows lets no ordinary program in. |
| The line to the AI | With OpenAI and Foundry it stays open between two questions and is closed after four minutes without one. Freefall asks for nothing to be stored. As long as it is open, the provider keeps the last question and answer in memory. |
| Research on a page, or a long text | The text of the whole page or chat, also what is scrolled away, and the names of its links. Of a very long one about 36,000 letters around what is on the screen. The addresses of the links stay on this PC. |
| What Freefall draws on the screen | It is in no picture. A short description in words goes along, such as "Nina 0" and its place, so that you can say "make it red". |
| What is playing | The title of the song or video that Windows shows, with each request. |
| Saved logins | In a file in your Windows profile, encrypted for your Windows account. Other programs that run under your account could open it unless you set a passphrase. |
| What Freefall remembers about you, own words and own commands | In plain files in your Windows profile. What it remembers goes along with each request, so that the AI knows whom it works for. You can read and delete it in the settings under Memory. Passwords, codes and bank details are not kept. |
| The conversation | Freefall can work with Codex, the open agent of OpenAI, as a program on this PC. It keeps what was said and done for the next task, in memory only: nothing of it is written to the disk, and it is forgotten after 20 minutes without a word. It gets no key and sends nothing by itself. All of it goes through Freefall to the AI you chose. The AI gets the earlier words and results of the conversation again, but only the newest screen. |
| A chess board | Freefall reads it on this PC. In the middle of a game the AI gets one picture of the board alone, to tell what stands where. |
| Keys for a provider | In the Credential Manager of Windows, for that provider and address only. They are in no settings file, no log and no command line. Whoever would rather keep them in a file can put `NAME_API_KEY=…` into `.env.local` beside the program: it is only read, and everybody who can open that file can read it. |
| The list of models, and "Test it" | Both happen only when you press them, or when you begin to use a model. The test sends a plain picture with one red spot, and nothing of your screen. |
| Quick reflexes | For games and other quick things your AI model writes a small program, and this PC runs it. The program sees only the window in front, and it can only click and type there: it has no files and no network. What it reads and sees stays on this PC, except what it prints for the model. Programs that worked are kept in `habits.json` beside the memory, with the title of the window, your words and a tiny grey picture of how it looked, so that they can begin at once the next time. See and delete them in Settings → Memory, switch it off in Settings → General. |
| Logs | What you said, which window was in front, what the AI answered, what came of it and how long it took, for finding mistakes: one file for each day in `logs/activity`, for 45 days. They stay on this PC. Passwords and codes are taken out before anything is written. Sound, pictures, the text of pages and what you dictate are not in them. Switch them off or delete them in Settings → Safety. |

The windows of Freefall itself, its answers and what it draws are in no picture of the screen, neither its own nor one of another program.

Requests go over HTTPS with a checked certificate. Without encryption Freefall only talks to an address on your own PC or home network. What a provider keeps, and whether it learns from it, is up to that provider. Google says that it uses what is sent with a free Gemini key to improve its products, so use a key from a billed project for anything private.
