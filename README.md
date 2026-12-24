# Live Subtitles to English

Live English subtitles for live streams in other languages (German, Spanish, French and 24 more). Free, private, and it runs on your own PC: a Chrome extension listens to the stream tab's audio, a small local program translates it with [Whisper](https://github.com/openai/whisper) on your graphics card, and the English text appears over the video.

> **Status: beta (v0.5.2).** A personal project, used daily on one setup (Linux, Chrome, NVIDIA RTX 4070 Ti SUPER). It works there. Other setups are untested; see [Limits](#limits). Currently it only runs on twitch.tv.

## What you get
- English subtitles drawn over the video, a second or two behind the speaker.
- **Live preview:** words appear while the speaker is still talking, then the line is replaced by a more accurate version when the sentence ends.
- 27 languages plus Auto-detect, a names list (glossary) so nicknames come out right, text size / colour / background settings, drag-to-move, dark mode.
- No account, no paid service, no tracking. After the one-off model download it works offline.

## How it works
```
Chrome tab (stream) --audio--> extension --short audio chunks--> helper on 127.0.0.1:8765 --Whisper large-v3 (GPU)--> English text --> overlay on the video
```
- `extension/`: Chrome extension (Manifest V3). Captures the tab's audio, cuts it at pauses, shows the subtitles.
- `helper/`: Python program (FastAPI + [faster-whisper](https://github.com/SYSTRAN/faster-whisper)). Listens on your own computer only.

## Requirements
- A computer that can run the helper with a **NVIDIA graphics card, about 8 GB of free graphics memory** (Whisper `large-v3`). It can fall back to the processor, but that is far too slow for live use.
- Google Chrome (or another Chromium browser that can load unpacked extensions).
- Python 3.12 (3.15 does not work yet because a dependency has no build for it), `ffmpeg` only for the optional tests.
- About 3 GB of disk space for the model.

## Setup
```bash
git clone https://github.com/ZuluBax/Live-Subtitles-to-English.git
cd Live-Subtitles-to-English

python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt

helper/download_model.sh     # one-off, about 3 GB, resumes if interrupted
helper/run.sh                # starts the helper; leave it running
```
Then load the extension: open `chrome://extensions`, turn on **Developer mode**, press **Load unpacked** and choose the `extension` folder.

## Use it
1. Open a stream on twitch.tv.
2. Click the extension icon, pick the language the streamer speaks (Auto-detect works but can guess wrong on short clips), and press **Start subtitles**.
3. Press **Stop subtitles** when you are done.

The helper keeps the model out of memory until it is needed: opening the popup wakes it (about 15 seconds), and after 10 idle minutes it frees the graphics memory again so games can have it.

### Settings (in the popup)
| Setting | What it does |
|---|---|
| Language she speaks | 27 languages or Auto-detect. Picking the language yourself is more reliable. |
| Speed | How long each *final* line waits for a whole phrase. Longer waits are more accurate. The live preview shows words meanwhile. |
| Show words while she is talking | The live preview. Quicker, but a line can change a little as the sentence finishes. |
| Text size, colour, background | Looks. Drag the subtitles on the video to move them. |
| Dark mode | Popup only. Follows your computer until you flip the switch. |
| Save samples to check accuracy | Off by default. See [Checking accuracy](#checking-accuracy). |

### Better names: the glossary
Copy `helper/glossary.example.txt` to `helper/glossary.txt` and add names and special words (streamer, regular viewers, game terms), one per line. It applies to the next subtitle, no restart needed. This fixes most mangled nicknames.

### Start the helper automatically (Linux, optional)
Create `~/.config/systemd/user/live-subtitles-helper.service`:
```ini
[Unit]
Description=Live Subtitles to English helper

[Service]
ExecStart=/full/path/to/Live-Subtitles-to-English/helper/run.sh
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
```
Then `systemctl --user daemon-reload && systemctl --user enable --now live-subtitles-helper`.

## Checking accuracy
Machine translation makes mistakes, and where they come from matters. With **Save samples** on (the icon shows a red REC), the helper saves each finished sentence's audio and subtitle to `samples/` on your computer. Run:
```bash
.venv/bin/python tests/compare_samples.py
```
It writes a report with, for every sentence: the subtitle you saw, a fresh one, and what Whisper heard in the original language, so you can tell mishearing from mistranslating. Findings so far: hearing is good; most mistakes came from sentences cut into 2-second pieces and from unusual names, which is why the chunks are now longer and the glossary exists.

## Privacy and safety
- Audio is processed **only on your computer**. Nothing is sent to any translation or speech service.
- Network use: the one-off model download from Hugging Face. By default the address lookup for that download goes through Cloudflare's DNS-over-HTTPS (because some network-wide DNS filters block the file host); set `NO_DOH=1` to use your normal DNS.
- The helper listens on `127.0.0.1` only, answers only to local host names (blocks DNS-rebinding), requires a custom header that web pages cannot send, sends no CORS headers, and caps upload sizes. Details and test evidence: [docs/SECURITY.md](docs/SECURITY.md).
- **Save samples** stores the speaker's voice on your disk (`samples/`, private folder, capped at 300 MB, never committed). Use it for your own accuracy checks only; do not share or publish the recordings. Delete them with `rm -r samples`.
- The extension asks for: `tabCapture` (the tab's audio), `offscreen` (a hidden audio page), `storage` (your settings), `activeTab`, access to `http://127.0.0.1:8765/*` (the helper) and to `twitch.tv` pages (to draw the subtitles).

## Limits
- Whisper's built-in translation is good, not perfect. It can mishear, drop words, mangle slang and names, or occasionally invent a sentence. **Do not rely on it for anything important.**
- Delay is typically 1-2 seconds for the live preview and a few seconds for the final line.
- Quality is best for big languages (German, Spanish, French, Portuguese, Russian, Japanese...) and weaker for small ones.
- Tested only on Linux with Chrome and one NVIDIA card. Windows and macOS are untested (macOS has no CUDA).
- Chrome only loads it as an unpacked extension; it is not on the Chrome Web Store.

## Development
```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest helper     # helper tests (fake model, fast)
node --test extension/                # extension logic tests
.venv/bin/python tests/live_test.py   # real model on spoken test phrases (needs the helper running, espeak-ng, ffmpeg)
```
`tests/harness.html` runs the subtitle display code in a plain browser page with a stand-in for Chrome's APIs.

Notes for contributors: an offscreen page only has `chrome.runtime` (no `chrome.storage`), so settings reach it by message from `background.js`.

## Credits and licence
- Speech model: [Whisper](https://github.com/openai/whisper) by OpenAI (MIT). Runtime: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and [CTranslate2](https://github.com/OpenNMT/CTranslate2) (MIT). Model weights: [Systran/faster-whisper-large-v3](https://huggingface.co/Systran/faster-whisper-large-v3).
- This project is released under the MIT licence, see [LICENSE](LICENSE).
- This is an unofficial tool. It is not affiliated with, endorsed by or sponsored by Twitch or OpenAI. "Twitch" is a trademark of its owner and is used here only to say which website the extension works on. Streamers own their content; this tool only reads the audio of a tab you are watching, for your own use.
