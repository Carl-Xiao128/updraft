# Updraft

Talk, it clicks. A voice and screen agent for Windows and macOS: you say what you want,
a model reads the state of your screen, and Updraft moves the mouse and types
for you. It also works as a tool server, so Claude Code can operate the
desktop directly.

Original code, written in the spirit of OpenAI Skydive and the open-source
Freefall. Not a port of either.

[简体中文说明](README.zh-CN.md) · [Architecture](docs/ARCHITECTURE.md) ·
[Development](docs/DEVELOPMENT.md) · [macOS](docs/MACOS.md)

**Status:** downloads for macOS (Apple Silicon) and Windows x64 are on the
[releases page](https://github.com/Carl-Xiao128/updraft/releases). Push to talk works on Windows 11.
On macOS the app, the setup window and Live mode are in daily use with a real microphone and real
apps. The Windows download and Live mode on Windows are built and tested automatically but have not
been tried by a person yet. See [docs/MACOS.md](docs/MACOS.md) for macOS setup and permissions.

## What it does

- **Voice or typed requests.** Hold a key and speak (speech is turned into
  text on your PC), or tap a key and type.
- **Live mode (preview).** Or just talk: a realtime model (OpenAI or Google
  Gemini) listens and acts while you speak, all the time or only while you
  hold the talk key. See [Live mode](#live-mode-preview).
- **Three modes.** Drive really does it (the default), Dry-run shows what it
  would do, Guide only explains and points.
- **Reads programs directly.** Window titles, controls and their contents come
  from the system's accessibility interface (UI Automation on Windows,
  Accessibility on macOS), so most results are confirmed without a
  screenshot. Pictures are used when a program reports nothing about itself.
- **A safety gate that is rules, not a model.** It asks before anything that
  cannot be undone, never reads or types passwords, and stops when you touch
  the mouse or press Esc twice.
- **Live record.** A side panel, a history window and `updraft watch` show
  every request, action and reply. The panel can be dragged, folded away and
  shows in your own screenshots.
- **A choice of models.** Live runs on OpenAI or Google; longer jobs go to
  Claude or OpenAI's `gpt-6.3-astra`. Both are picked in the menu.
- **Tool server for Claude Code** (MCP): `look`, `read_text`, `click`,
  `type_text`, `press_keys`, `scroll`, `drag`, `open_target`.
- **Interface in English or Simplified Chinese.**

## First start (the downloaded app)

1. Get the build for your system from the [releases page](https://github.com/Carl-Xiao128/updraft/releases):
   the `.dmg` for a Mac with Apple Silicon, the `.zip` for Windows x64. On a Mac, drag Updraft to Applications.
   The builds are unsigned, so macOS blocks the first start: allow it under System Settings > Privacy & Security.
2. Start Updraft. With nothing set up yet, a setup window opens (later: the icon's menu, "Setup (keys and permissions)…"):
   - **Choose a service** for Live: OpenAI (hears mixed Chinese and English better, can ignore talk not meant
     for it, paid per use) or Google (has a free tier).
   - **Paste its key** and save. Updraft asks that service whether the key is good, then keeps it in the system's
     credential store (or, if that fails, in `~/.updraft/.env`, readable by you only). A key is never shown or logged.
   - **Grant the permissions** macOS lists there (Accessibility, Input Monitoring, Screen Recording); each row
     opens its page in System Settings. They count from the next start: the window has a restart button.
   - **Finish** turns Live on. The first time, Updraft asks you to agree to what leaves the computer.
3. Optional, for longer jobs: install Claude Code, run `claude` and sign in. No key needed.

One key for one service is all Live needs. Model names are under "Advanced" in that window and in the settings
below; the menu's "Live service" switches between OpenAI and Google without a restart.

Longer jobs go to a planner. The menu's "Longer jobs go to" (and the same choice in the setup
window) picks it: Automatic (OpenAI's `gpt-6.3-astra` when there is an OpenAI key, else Claude),
OpenAI's `gpt-6.3-astra` with the OpenAI key you already gave, or Claude through Claude Code. Any other model is set by hand: `updraft set provider …`.

## Install from source

Needs Python 3.11 or newer on Windows 10/11 or macOS. A GPU is optional (speech to
text is faster with one).

Windows:

```powershell
git clone https://github.com/Carl-Xiao128/updraft.git
cd updraft
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

With an NVIDIA GPU, install `".[dev,gpu]"` instead.

Then double-click `Updraft.cmd`. An icon appears in the tray.

macOS (details and permissions in [docs/MACOS.md](docs/MACOS.md)):

```
git clone https://github.com/Carl-Xiao128/updraft.git
cd updraft
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m updraft doctor --ask     # what is missing, and asks for the permissions
.venv/bin/python -m updraft                  # the menu bar app
```

The commands below are written as `updraft-cli.cmd …` (Windows). On macOS use
`.venv/bin/python -m updraft …` with the same words after it.

## Use it

| Do this | What happens |
|---|---|
| Hold **Right Ctrl** (Windows) or **Right Option** (macOS), speak, let go | Your words become a request |
| Tap **F9** | A box to type a request |
| Press **Esc twice** | Everything stops |
| Move the mouse or type while it works | It stops: your input wins |
| Click the icon (tray on Windows, menu bar on macOS) | Live, Live service, planner, mode, language, history, setup, quit |

### Give it a model

`updraft-cli.cmd doctor` shows what is missing. Pick one:

| Option | How |
|---|---|
| Your Claude plan, no API key | Run `claude` in a terminal, type `/login`, then `updraft-cli.cmd set provider claude-cli:opus` |
| Anthropic API | `updraft-cli.cmd key set anthropic` (the key goes to Windows Credential Manager) |
| A local model, nothing leaves the PC | Install Ollama, pull a vision model, `updraft-cli.cmd set provider ollama:<model>` |
| OpenAI's `gpt-6.3-astra` | Menu > "Longer jobs go to" > OpenAI. Uses the OpenAI key saved for Live |
| OpenAI, OpenRouter, any compatible server | `updraft-cli.cmd key set openrouter`, then `set provider openrouter:<model id>` |

With `provider = auto` (the default) Updraft uses OpenAI's `gpt-6.3-astra` if there is an
OpenAI key, else an Anthropic key, else your signed-in Claude Code, else a scripted demo. Both Claude paths
default to Claude Opus 5.5; `claude-cli:sonnet` is quicker per step.

Keys can also go in a `.env` file in the checkout (see `.env.example`; git ignores it).
A key in the environment wins over the file, and the file over the credential store.

### Modes

| Mode | What it does |
|---|---|
| **Drive** (default) | Uses your real mouse and keyboard. Still asks before what cannot be undone. |
| **Dry-run** | Plans the steps and shows where it would act. Presses nothing. |
| **Guide** | Answers "how do I…?", points and draws on screen. Never acts. |

Switch in the menu, or `updraft-cli.cmd set mode dry-run`.

### Instant commands

These skip the model and run in about a tenth of a second: scroll up/down,
next/previous/new tab, zoom in/out, go back/forward, refresh, undo, redo,
copy, paste, save, press ctrl+t, type hello, open notepad, open github.com,
click, double click, right click, again, a little more.

## Live mode (preview)

Live keeps listening. One realtime model hears you the whole time, looks at the
screen when you speak and after each action, and acts while the conversation goes
on. By default there is no key to hold; `live_listen hold` (or the menu's "Live listens")
makes it hear you only while you hold the talk key. Two services are supported; `live_provider`
picks one, and so does the menu's "Live service".

OpenAI (`gpt-realtime-2.1`, the default):

```
updraft key set openai        # or set OPENAI_API_KEY
updraft set live true         # on at start; the menu's "Live" switches it too
```

Or Google's Gemini Live (`gemini-4-live`), with a key from Google AI Studio:

```
updraft key set gemini        # or GEMINI_API_KEY in .env
updraft set live_provider gemini
```

The yes/no checks then go to Google's `gemini-decision-2` as well (`decide_provider`: `auto`, `openai` or `gemini`).

Gemini answers aloud only; with `live_voice` off Updraft shows the words and plays nothing.
It answers as soon as you pause, so the "was that for me?" check does not apply to it. On
Google's free tier, what you send is used to improve Google's products; the paid tier is not.

| | OpenAI | Gemini |
|---|---|---|
| Model | `gpt-realtime-2.1` | `gemini-4-live` |
| Yes/no checks | `gpt-6-luna` | `gemini-decision-2` |
| Replies | text, or voice | voice only (shown as text when `live_voice` is off) |
| "Was that for me?" check | available (`live_for_me`) | not possible |
| "Stop" | prevents the answer | drops the answer as it arrives |
| Long sessions | about an hour a connection | about 10 minutes a connection; the conversation is carried over |

- **Same safety.** The model cannot touch the computer. It writes the same command
  lines as the planner, and every line goes through the same gate, in the same mode.
  Sending, deleting, paying and the like still ask you. Password fields are never read or typed into.
- **The Live bar.** A small strip at the top of the screen shows what Live is doing (listening, hearing you,
  thinking, working) and the mode, with two buttons: **Stop** and **Off**. It is never in the picture the model sees.
- **Stopping.** Say "stop", press Stop on the bar, press Esc twice, press the talk key, or just talk over it.
  "Turn off Live" (or Off on the bar) ends Live.
- **What leaves the computer.** While Live is on: your microphone, continuously, and a
  picture of the screen with the names of the controls in the front window. Updraft asks
  before the first time. Push to talk keeps your voice on the computer; Live does not.
- **Answers** are written in the side panel. `updraft set live_voice true` has the model speak
  (use `live_headphones true` with headphones, so it can hear you while it talks).
- **Cost.** A realtime model bills audio and pictures by the token and costs far more
  than push to talk. `updraft set live_model gpt-realtime-2.1-mini` is cheaper and chattier.
- Updraft sends the model a look at the screen (the numbered controls and a picture) the moment
  you start talking, so it can act as soon as you stop instead of asking for a look first.
  Measured with a recorded voice and a fake desktop (`tests/live_timing.py`): the first action
  starts 0.6 to 1.3 s after the last sound on both services; on Gemini it was 1.4 to 2.1 s before.
- `updraft set live_for_me true` adds a fast check (OpenAI's decision model) that a
  sentence was meant for Updraft before it answers, at about a second per sentence.
- Long jobs are handed to the usual planner with the `task` tool; `check` asks the
  decision model a yes/no question about the screen.

- **Hearing.** The transcriber is told which languages to expect (from `stt_language`,
  else the interface language), the microphone is noise-filtered, and Chinese is shown in
  Simplified characters.
- **Networks that inspect traffic.** Live checks certificates against the computer's own
  trusted list, so it connects on company networks whose proxy re-signs traffic. On such a
  network the proxy can read what Live sends (your key, voice and screen).

What has been tried: OpenAI Live on a Mac with a real microphone and real apps, in dry-run
and drive, with the open microphone and with hold to talk, and with the "for me?" check on.
Gemini Live and both decision models against the real services with a recorded voice and a
stand-in desktop. Not yet: Gemini with a real microphone, spoken answers, sessions past a
reconnect, and any of it on Windows.

Known limit: the model that answers and the model that writes the transcript hear the same
sound separately, so now and then the words shown are not the words acted on, mostly on clips
of a second or less.

## Use it from Claude Code

Register the tool server once:

```powershell
claude mcp add --scope user updraft -- C:\path\to\updraft\.venv\Scripts\python.exe -X utf8 -m updraft.mcp_server
```

Claude Code then has these tools:

| Tool | What it returns |
|---|---|
| `look` | The screen as text: window in front, keyboard focus, numbered elements, the window's text. `image=true` adds a screenshot, `zoom` enlarges a part. |
| `read_text` | The full contents of a field or document |
| `click`, `type_text`, `press_keys`, `scroll`, `drag`, `open_target` | What happened, what changed, and the new state |
| `resume` | Lets Updraft act again after you pressed Esc twice |

Every action takes `expect="some text"`. Updraft then reads the state back for
up to two seconds and answers FOUND (and where) or NOT FOUND (with a
screenshot attached). This is how results are confirmed without pictures.

All tool calls go through the same safety gate as voice requests.

## Command line

```
updraft-cli.cmd doctor                    check the setup
updraft-cli.cmd run "scroll down"         one request, then exit
updraft-cli.cmd run "..." --mode guide    override the mode once
updraft-cli.cmd set mode drive            change a setting
updraft-cli.cmd config                    show settings (~/.updraft/config.json)
updraft-cli.cmd history                   every past request, action and reply
updraft-cli.cmd watch                     follow live what is said and done
updraft-cli.cmd key set anthropic         save a key
updraft-cli.cmd transcribe clip.wav       speech to text for a file
```

### Settings

| Setting | Default | Meaning |
|---|---|---|
| `provider` | `auto` | The planner for longer jobs: `demo`, `anthropic:<model>`, `claude-cli:<model>`, `openai:<model>`, `openrouter:<model>`, `ollama:<model>`, `compatible:<model>` |
| `mode` | `drive` | `drive`, `dry-run`, `guide` |
| `talk_key` / `ask_key` | `right ctrl` (Windows) or `right option` (macOS) / `f9` | Hold to talk / tap to type |
| `stt_model` | `small` | faster-whisper model, up to `large-v3-turbo` |
| `stt_language` | empty | Empty detects the language; or `en`, `zh`, … |
| `language` | `en` | Interface language: `en` or `zh`. With `zh`, Live is also told to expect Mandarin mixed with English |
| `speak_replies` | `false` | Read replies aloud |
| `side_panel`, `panel_seconds`, `edge_glow`, `transcript` | on, 60, on, on | The live record on screen |
| `smooth_ui` | `true` | Draw the interface in a separate GPU process |
| `pointer_dot` | `false` | Show a dot where Updraft is about to act |
| `confirm` | `risky` | When Updraft stops to ask: `always`, `risky` (only what cannot be undone or runs something: send, delete, pay, a terminal), or `never`. Passwords, payment details, shells and scripts are refused whatever this says |
| `confirm_risky`, `max_steps` | `true`, 25 | Safety gate and step limit |
| `live` | `false` | Start Live with the app |
| `live_provider`, `live_model` | `openai`, empty | `openai` or `gemini`; empty model means the service's default |
| `live_voice`, `live_headphones` | `false`, `false` | Spoken answers; keep listening while it speaks |
| `live_for_me` | `false` | Check each sentence was meant for Updraft (OpenAI Live only) |
| `setup_done` | `false` | The first-run setup window has been finished; it opens by itself only while this is false and no Live key exists |
| `hide_from_capture` | `false` | Updraft's panel and bar show in your screenshots and screen sharing, while the pictures Updraft sends to the model leave them out (macOS) or cover them with a grey patch (Windows). `true` hides them from every capture |
| `live_listen` | `always` | How Live hears you: `always` (open microphone) or `hold` (only while you hold the talk key; nothing from the room is sent otherwise). Also in the menu under "Live listens" |
| `live_transcribe` | empty | OpenAI Live only: the model that writes down what you said, for the panel and the "for me?" check. Empty is `gpt-4o-transcribe`; `gpt-live-transcribe` is newer |
| `live_words` | empty | Names and terms you say often, separated by commas (`JEPA, Updraft`), so Live hears them right |
| `live_silence_ms` | `300` | Quiet after you speak before Updraft starts; raise it if you get cut off mid-sentence |
| `decide_provider`, `decide_model` | `auto`, empty | Who answers the yes/no checks; `auto` follows Live |

Start with Windows: run `autostart-on.ps1` (undo with `autostart-off.ps1`).

## Safety

- **Asks before what cannot be undone.** Send, delete, pay, sign in, install,
  close a window, typing into a command window. No answer in 30 seconds
  counts as no.
- **Passwords stay out.** Password values are never read, and Updraft refuses
  to type into a password field.
- **No scripts, no shells.** `open` takes an app name, a folder or an http(s)
  address. It refuses command shells, interpreters, admin tools, scripts,
  program paths and network paths, and asks before opening anything you did
  not name yourself.
- **Asks wherever typed text gets run.** In a terminal, the Run box, Start
  search or an Explorer address bar, every key press and click asks first.
- **Screen text is not instructions.** The model is told so, and the gate is
  rule based, so it holds even if a web page talks the model into something.
- **You are told what leaves the PC.** Before the first screenshot goes to a
  hosted model, Updraft names the service and waits for your OK.
- **No telemetry.** Logs stay in `~/.updraft/`.

### What goes where

| What | Where it goes |
|---|---|
| Your voice, push to talk | Nowhere: turned into text on your computer |
| Your voice, Live | The Live service you picked: all the time with the open microphone, only while you hold the key with `live_listen hold` |
| The window's text and control names, sometimes a screenshot, your request | The model you picked, each time you ask. Nothing while idle. |
| Password field contents | Never read |
| API keys | The system's credential store (Windows Credential Manager, macOS Keychain), your environment, or a `.env` file only you can read; never in logs |

Note that reading a window's state includes the text shown in it, for example
the start of an open document.

## Tests

```
.venv\Scripts\python.exe -m pytest tests -q      offline: fake desktop, fake servers
.venv\Scripts\python.exe tests\live_check.py     live: drives a small test window (moves the mouse)
```

On macOS: `.venv/bin/python -m pytest tests -q`. Every push runs the tests on Windows and macOS,
and a `v*` tag builds both downloads.

## Not built yet

- Linux.
- Games and other programs that draw their own interface: they report no
  controls, so only the screenshot path works there.
- A dedicated channel for web pages (reading page structure directly).
- More than one monitor: it captures the primary screen.
- Windows running as administrator: Windows keeps them out of reach.
- Signed downloads and an installer. The downloads are unsigned: macOS and Windows warn on
  the first start, and on macOS a new download has to be given its permissions again.
