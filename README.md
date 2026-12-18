# Updraft

Talk, it clicks. A voice and screen agent for Windows: you say what you want,
a model reads the state of your screen, and Updraft moves the mouse and types
for you. It also works as a tool server, so Claude Code can operate the
desktop directly.

Original code, written in the spirit of OpenAI Skydive and the open-source
Freefall. Not a port of either.

[简体中文说明](README.zh-CN.md) · [Architecture](docs/ARCHITECTURE.md) ·
[Development](docs/DEVELOPMENT.md) · [macOS port plan](docs/MACOS.md)

**Status:** works on Windows 11. macOS is planned, not built: see the port plan.

## What it does

- **Voice or typed requests.** Hold a key and speak (speech is turned into
  text on your PC), or tap a key and type.
- **Three modes.** Dry-run shows what it would do, Drive really does it,
  Guide only explains and points.
- **Reads programs directly.** Window titles, controls and their contents come
  from Windows UI Automation, so most results are confirmed without a
  screenshot. Pictures are used when a program reports nothing about itself.
- **A safety gate that is rules, not a model.** It asks before anything that
  cannot be undone, never reads or types passwords, and stops when you touch
  the mouse or press Esc twice.
- **Live record.** A side panel, a history window and `updraft watch` show
  every request, action and reply.
- **Tool server for Claude Code** (MCP): `look`, `read_text`, `click`,
  `type_text`, `press_keys`, `scroll`, `drag`, `open_target`.
- **Interface in English or Simplified Chinese.**

## Install

Needs Windows 10/11 and Python 3.11 or newer. A GPU is optional (speech to
text is faster with one).

```powershell
git clone https://github.com/Carl-Xiao128/updraft.git
cd updraft
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

With an NVIDIA GPU, install `".[dev,gpu]"` instead.

Then double-click `Updraft.cmd`. An icon appears in the tray.

## Use it

| Do this | What happens |
|---|---|
| Hold **Right Ctrl**, speak, let go | Your words become a request |
| Tap **F9** | A box to type a request |
| Press **Esc twice** | Everything stops |
| Move the mouse or type while it works | It stops: your input wins |
| Right-click the tray icon | Mode, language, history, spoken replies, quit |

### Give it a model

`updraft-cli.cmd doctor` shows what is missing. Pick one:

| Option | How |
|---|---|
| Your Claude plan, no API key | Run `claude` in a terminal, type `/login`, then `updraft-cli.cmd set provider claude-cli:opus` |
| Anthropic API | `updraft-cli.cmd key set anthropic` (the key goes to Windows Credential Manager) |
| A local model, nothing leaves the PC | Install Ollama, pull a vision model, `updraft-cli.cmd set provider ollama:<model>` |
| OpenAI, OpenRouter, any compatible server | `updraft-cli.cmd key set openrouter`, then `set provider openrouter:<model id>` |

With `provider = auto` (the default) Updraft uses an Anthropic key if there is
one, else your signed-in Claude Code, else a scripted demo.

### Modes

| Mode | What it does |
|---|---|
| **Dry-run** (default) | Plans the steps and shows where it would act. Presses nothing. |
| **Drive** | Uses your real mouse and keyboard. |
| **Guide** | Answers "how do I…?", points and draws on screen. Never acts. |

Switch in the tray menu, or `updraft-cli.cmd set mode drive`.

### Instant commands

These skip the model and run in about a tenth of a second: scroll up/down,
next/previous/new tab, zoom in/out, go back/forward, refresh, undo, redo,
copy, paste, save, press ctrl+t, type hello, open notepad, open github.com,
click, double click, right click, again, a little more.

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
| `provider` | `auto` | `demo`, `anthropic:<model>`, `claude-cli:<model>`, `openai:<model>`, `openrouter:<model>`, `ollama:<model>`, `compatible:<model>` |
| `mode` | `dry-run` | `dry-run`, `drive`, `guide` |
| `talk_key` / `ask_key` | `right ctrl` / `f9` | Hold to talk / tap to type |
| `stt_model` | `small` | faster-whisper model, up to `large-v3-turbo` |
| `stt_language` | empty | Empty detects the language; or `en`, `zh`, … |
| `language` | `zh` | Interface language: `zh` or `en` |
| `speak_replies` | `false` | Read replies aloud |
| `side_panel`, `panel_seconds`, `edge_glow`, `transcript` | on, 60, on, on | The live record on screen |
| `smooth_ui` | `true` | Draw the interface in a separate GPU process |
| `pointer_dot` | `false` | Show a dot where Updraft is about to act |
| `confirm_risky`, `max_steps` | `true`, 25 | Safety gate and step limit |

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
| Your voice | Nowhere: turned into text on your PC |
| The window's text and control names, sometimes a screenshot, your request | The model you picked, each time you ask. Nothing while idle. |
| Password field contents | Never read |
| API keys | Windows Credential Manager or your environment; never in files or logs |

Note that reading a window's state includes the text shown in it, for example
the start of an open document.

## Tests

```
.venv\Scripts\python.exe -m pytest tests -q      offline: fake desktop, fake servers
.venv\Scripts\python.exe tests\live_check.py     live: drives a small test window (moves the mouse)
```

## Not built yet

- macOS and Linux (see [docs/MACOS.md](docs/MACOS.md)).
- Games and other programs that draw their own interface: they report no
  controls, so only the screenshot path works there.
- A dedicated channel for web pages (reading page structure directly).
- More than one monitor: it captures the primary screen.
- Windows running as administrator: Windows keeps them out of reach.
- An installer. For now it runs from a checkout.
