# Architecture

## The flow of one request

```mermaid
flowchart TD
    V[Voice: hold the talk key] -->|speech to text on this PC| T[Request text]
    K[Typed: ask key] --> T
    T --> I{Instant command?}
    I -->|yes, no model needed| L[Command lines]
    I -->|no| O[Observe: window, focus, elements, text, screenshot]
    O --> M[Model writes one command per line]
    M --> L
    L --> G{Safety gate}
    G -->|refuse| R[Reported, not done]
    G -->|ask first| C[Confirm dialog] -->|yes| A
    C -->|no or 30 s| R
    G -->|allow| A[Act: mouse and keyboard]
    A --> W[Wait until the screen has reacted]
    W -->|task not finished| O
    W -->|done| S[Reply, side panel, history]
```

1. **Request.** Voice is recorded while the talk key is held and turned into
   text locally (faster-whisper). Chinese output is converted to Simplified.
2. **Instant path.** `instant.py` maps simple requests ("scroll down", "open
   notepad") straight to command lines. No model, about 0.1 s.
3. **Observe.** `desktop.py` collects the front window, the numbered
   interactive elements (UI Automation) and a screenshot scaled for the model.
4. **Plan.** The model answers in a small line grammar (`grammar.py`):
   `click #7`, `type "text"`, `key ctrl+s`, `scroll`, `drag`, `open "app"`,
   `say`, `done`. Lines are executed as they stream in.
5. **Gate.** `safety.py` decides allow, ask first or refuse, using rules only.
6. **Act.** The system backend (`platform/windows.py`) sends real input (SendInput). Before each action the
   agent checks that the target element is still where the model saw it and
   that the person has not moved the pointer.
7. **Settle.** The agent waits until the screen has changed and gone quiet,
   then looks again. The loop ends on `done`, a stop, or `max_steps`.

## Processes

```mermaid
flowchart LR
    subgraph Main[python -m updraft: tray app]
      H[Keyboard hook] --> AP[app.py]
      AP --> AG[agent.py]
      AP --> VO[voice.py]
      AP --> OV[overlay.py]
    end
    OV -- JSON lines on stdin/stdout --> FX[python -m updraft.fx: Qt Quick interface, GPU]
    AG -- request --> CLI[claude CLI, pre-warmed] 
    AG -- or HTTPS --> API[Anthropic / OpenAI-compatible / Ollama]
    CC[Claude Code] -- MCP over stdio --> MS[python -m updraft.mcp_server]
    MS --> AG2[agent.py: same gate, no model]
    MS -- JSON lines --> FX2[its own interface process]
```

- **Tray app** (`app.py`): keyboard hook, tray icon, settings, the agent.
- **Interface process** (`fx.py` + `*.qml`): all drawing (voice capsule, marks,
  confirm dialog, history window) in a separate GPU-rendered process, driven by
  JSON lines from `fxlink.py`. If it fails to start, the Tk versions
  (`capsule.py`, `panel.py`, `glow.py`, `history.py`) draw instead.
- **Tool server** (`mcp_server.py`): a hand-written MCP server (newline
  delimited JSON-RPC 2.0 over stdio). It builds an `Agent` without a model and
  routes every tool call through `Agent._do_line`, so the gate applies.

## Modules

| File | Job |
|---|---|
| `__main__.py` | Command line: app, run, doctor, set, config, history, watch, key, transcribe |
| `app.py` | Tray app: hook, modes, warm-up, wiring |
| `agent.py` | The observe, plan, act loop; settle logic; takeover detection |
| `grammar.py` | The command lines a model may write, and their parser |
| `instant.py` | Requests that need no model |
| `safety.py` | The gate: allow, ask first, refuse; cleaning of screen text |
| `providers.py` | Models: Anthropic API, Claude CLI (pre-warmed), OpenAI-compatible, demo |
| `desktop.py` | One object for everything the agent does to the desktop |
| `platform/__init__.py` | Chooses the backend for this system: `system` and `elements` |
| `platform/common.py` | Shared by every backend: `Element`, the keyboard-watch rules, the change record |
| `platform/windows.py` | Windows only: input, keyboard hook, windows, screen sample, change events, starting programs |
| `platform/windows_elements.py` | Windows only: UI Automation elements, text, reading a control |
| `platform/unsupported.py` | Any other system: same names, finds nothing, refuses to act |
| `live.py` | Live mode: one realtime session (microphone in, tool calls out); its `act` tool runs command lines through `Agent.lines` and the gate |
| `livewire.py` | The message formats of the two realtime services (OpenAI Realtime, Gemini Live) behind one set of calls; `live_provider` picks one |
| `decide.py` | Yes/no judgments from a small fast model (OpenAI `gpt-6-luna` or Google `gemini-decision-2`; `decide_provider` picks, `auto` follows Live): "has this happened?", "was that for me?" |
| `screen.py` | Capture and scaling; coordinates between screen and model picture |
| `voice.py` | Microphone, speech to text, spoken replies |
| `overlay.py` | The on-screen companion; chooses the GPU process or Tk |
| `fx.py`, `fxlink.py`, `overlay.qml`, `dialogs.qml`, `history.qml` | The GPU interface process and its link |
| `capsule.py`, `panel.py`, `glow.py`, `history.py` | Tk fallback interface and the history store |
| `mcp_server.py` | Tool server for Claude Code |
| `config.py`, `i18n.py` | Settings in `~/.updraft/config.json`; interface texts |

Only the two Windows modules in `platform/`, parts of `voice.py` (spoken
replies), `fx.py` (overlay protection) and the Tk drawing (`overlay.py`,
`capsule.py`, `panel.py`, `glow.py`) are tied to Windows. The agent reaches the
system only through `desktop.py`; the app, the command line and the tool
server also use `platform.system` for the keyboard watch and start-up. macOS
has its own pair, `platform/macos.py` and `platform/macos_elements.py`, and
draws through `overlay_fx.py` (the Qt process only); see `docs/MACOS.md`.

## Knowing what happened without a picture

The tool server confirms results in this order, cheapest first:

1. **Read back.** After an action it reads the window title, the focused
   control and its contents, the element list and the window's text, and
   reports the difference. With `expect`, it polls this state for up to 2 s.
2. **System events.** `ChangeWatch` (in the system backend) listens to Windows accessibility
   events (window to front, created, value changed, …) to know when the
   desktop has reacted and gone quiet.
3. **Screen sample.** A 172x72 sample of the screen, compared before and
   after, for programs that send no events.
4. **Screenshot.** Only when asked, when `expect` is not found, or when the
   program reports almost nothing about itself.

Measured on the Windows calculator: its buttons send no events and change too
few pixels for the sample, but the result is readable from the window's text
0.33 s after the click. Read back is the reliable check; events and samples
only decide how long to wait.

## Safety model

The gate is code, not a prompt. The same checks run for voice requests, typed
requests and tool calls:

- Refuse: password fields, command shells, interpreters, admin tools, scripts.
- Ask first: sending, deleting, paying, signing in, installing, closing,
  anything typed where text gets run, opening things the person did not name.
- Stop: the person moves the pointer or types (takeover), or presses Esc twice.
- Text read from the screen is cleaned (control characters, lookalike marks)
  and passed to the model as content, never as instructions.

## Data on disk

Everything lives in `~/.updraft/`: `config.json`, `app.log`, `fx.log`, `transcript.log`, `history.jsonl`,
`runs/` (timings only), `system-<hash>.txt` (the prompt handed to the CLI),
`fx-mcp.log`. API keys are in the system credential store, never in files.
