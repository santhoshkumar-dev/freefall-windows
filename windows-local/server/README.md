# The ear of Freefall on a server

Freefall can understand speech without a speech model on the PC. The PC sends the sound of somebody who talks, this server sends back the words.
Built with Indic-Transcribe-Flex from Bodhan AI / AI4Bharat: English and 26 languages of India.

**What goes there:** the sound of a phrase, while it is said, over an encrypted connection. Nothing is kept: no sound, no words, no log of either.
**What never does:** passwords and codes that Freefall asks for, what is said while it sleeps (unless it sounds like its name), and the names on the screen.
Somebody who says “my password is …” without being asked has already sent that sentence when Freefall understands what it is.

The gateway of the paid Freefall plan is something else: it is in [gate](gate/README.md).

## What it needs

- 4 cores with AVX2, 3 GB of memory for the program, 4 GB on the disk. No graphics card.
- Docker, and Traefik as Coolify sets it up (a network called `coolify`, a certificate resolver called `letsencrypt`).
- A name that leads to the server, such as `ear.example.com`.

## Setting it up

1. Copy this folder to the server, for example to `/opt/freefall-ear`.
2. Fetch the model and make the faster version of it (`python tools/get_languages.py` fetches it as well):
   `python smaller.py models/Indic-Transcribe-flex-mixed-Q8_0.gguf models/ear.gguf /path/to/libggml-base.so`
   The library is part of the Python package `transcribe-cpp-native`. `numpy` is needed too.
3. Write `.env`:
   ```
   EAR_NAME=ear.example.com
   EAR_ADDRESS=203.0.113.7
   ```
   `EAR_ADDRESS` is the address of the server itself. Programs with a key are told it and connect straight to it, because a proxy in front of the name may take a long way round
   (measured: 46 ms straight, 360 to 900 ms through a proxy). Leave it empty when nobody is to know it.
4. Make a key for each PC. Only its fingerprint is kept here, in a file in `keys/` (it is read again when it changes, and only the user 10001 needs to read it):
   ```
   python -c "import secrets,hashlib,json; k='ffe_'+secrets.token_urlsafe(32); print('key:',k); print(json.dumps({hashlib.sha256(k.encode()).hexdigest(): 'whose it is'}))"
   ```
5. `docker compose -f compose.yml up -d --build`. `https://ear.example.com/health` says “well”.

On the PC: the key is kept by Windows (`credential("ear", "https://ear.example.com", "save", key)` in `ffdrive/cloud.py`), and `ear_server` in the settings is the address.
A PC without the speech model uses the server by itself. One that has the model asks it only when that is chosen in Settings → Voice, or with “listen on the server”.

## How fast it is

On a rented server with 4 shared cores (AMD EPYC), sentences of 2 to 5 seconds: the words are there 1.6 s after the last sound, 1.1 s at best. Four people who talk at once without a
pause wait 2 to 3 s. On a PC with a good graphics card it is 0.5 s. Three threads are the fastest there; with four it blocks itself as soon as something else runs.

## The license of the model

Its own service may run it for its own product. Nobody else may get direct access to it, so do not give keys to other programs, and the line “Built with Indic-Transcribe-Flex from
Bodhan AI / AI4Bharat.” has to be seen in the app. The full text is on the page of the model.
