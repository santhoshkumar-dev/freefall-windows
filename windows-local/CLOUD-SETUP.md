# Who thinks for Freefall

Open the settings with the gear in the black field, by the tray icon, or by saying "Freefall settings", and go to **AI model**. The welcome shows the same page at the first start.

## My own API key

1. Choose the provider. There are 43, and "Add a provider of your own…" takes any other that understands the API of OpenAI: give it a name and its address, such as `https://llm.example.com/v1`.
2. Paste the key and press **Save**. It goes into the Credential Manager of Windows. A provider of your own may also work without one.
3. Choose the model. **Refresh** gets the list from the provider. It should be one that sees pictures.
4. **Test it** sends a small picture with one red spot. So Freefall learns whether the model sees, and whether it counts places in pixels or from 0 to 1000. This request may be billed.
5. **Use this.** The words above the button say what goes there from then on.

Azure OpenAI, Alibaba and Amazon Bedrock also need the address of your own resource. Microsoft Foundry with a settings file (`.env`) shows up once such a file was chosen.

## Codex, the agent

When Codex is installed on this PC (`npm install -g @openai/codex`), it is the agent: its open app server keeps the conversation and runs the loop, and the eyes, hands and checks of Freefall are its tool. It uses the provider that you chose here, not an account of OpenAI, and your own Codex settings are not touched: Freefall gives it a folder `codex` of its own. Without Codex, or when it does not answer, Freefall's own loop does the same work. `"agent": "own"` in `desk-settings.json` always takes that one.

Skills can be put into the folder `skills`, each in a folder with a file `SKILL.md` that begins with a name and a description, as Codex knows them. Freefall reads one when a task fits.

Reading long pages costs the most. With `"reader": "NAME"` in `desk-settings.json`, another model of the same provider does only that, such as a smaller one. Everything on the screen is still done by the model that you chose. If the reader does not answer, the usual model reads.

## A model on this PC

Start a model server first, for example Ollama or LM Studio, with a model that sees pictures, such as qwen3-vl. Give it 32,000 tokens of context: the guide of Freefall alone has about 6,000, and Ollama silently cuts off what does not fit. Freefall finds Ollama, LM Studio, llama.cpp, Jan, KoboldCpp, GPT4All and vLLM by itself. For a server on another PC at home enter its address.

A model that cannot see works too, but only by the names of buttons and texts. Smaller models understand less than the large ones: how well one works has to be tried.

## The Freefall plan

An account with credits instead of keys of your own. One credit is worth 10 paise of what speech recognition and AI cost: a minute of speech takes about 5 credits, a usual request to the AI about 1.

It shows only with the switch `FREEFALL_PAID_PLAN=1`, and it is open when two addresses are known: `FREEFALL_OFFICE`, the server that keeps the accounts and takes the payments with Razorpay, and
`FREEFALL_GATE`, the gateway to the AI and the speech service. They stand in `freefall.env` or `.env.local` beside the program, see [freefall.env.example](freefall.env.example).
[server/gate/README.md](server/gate/README.md) says how to set up the gateway. No key of Razorpay, of the AI or of the speech service is ever on the PC of a customer.

[HANDS-FREE.md](HANDS-FREE.md) has everything you can say. [PRIVACY.md](PRIVACY.md) says what leaves the PC. [CLOUD-PROVIDERS.md](CLOUD-PROVIDERS.md) has notes on the providers.
