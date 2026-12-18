![Updraft Python edition, an AI desktop agent for macOS and Windows that reads your screen and works across apps](docs/images/social-preview.png)

# Updraft

Use voice or text to work in Windows and macOS apps. Updraft reads the active window, previews or carries out each step, and keeps a record you can review. The Python edition supports local speech recognition and can serve desktop tools to an MCP client.

[简体中文](README.zh-CN.md) · [Downloads](https://github.com/Carl-Xiao128/updraft/releases/latest) · [Rust edition](https://github.com/Carl-Xiao128/updraft-rust) · [MIT License](LICENSE)

<img src="docs/images/dry-run.png" width="470" alt="Updraft Python record panel previewing three steps for drafting a note in Dry-run mode.">

*The record panel with an example request in Dry-run mode.*

## Quick start

Download the package for your machine. [Latest Python release](https://github.com/Carl-Xiao128/updraft/releases/latest)

| Platform | Package | Launch |
| --- | --- | --- |
| macOS on Apple silicon | `Updraft-<version>-macos-arm64.dmg` | Drag **Updraft** to Applications and open it from there. |
| Windows x64 | `Updraft-<version>-windows-x64.zip` | Extract the archive and open `Updraft.exe`. |

The release builds are unsigned. On macOS, follow Apple's instructions if Gatekeeper blocks an app you have verified and trust. [Apple Support](https://support.apple.com/en-us/102445)

Try an instant command with the demo provider before configuring a model. Dry-run displays the planned scroll and leaves the mouse and keyboard untouched.

**macOS**

```bash
/Applications/Updraft.app/Contents/MacOS/Updraft run "scroll down" --mode dry-run --provider demo
```

**Windows** (from the extracted app folder)

```powershell
.\updraft-cli.exe run "scroll down" --mode dry-run --provider demo
```

## Set up voice and models

Open **Setup (keys and permissions)** from the menu bar or system tray. Choose OpenAI or Gemini for Live mode, then grant the permissions shown by the app. On macOS, use **Restart Updraft** after changing permissions. [macOS setup and permissions](docs/MACOS.md)

<img src="docs/images/setup.png" width="600" alt="Updraft Python setup window with OpenAI and Google service choices, an empty API key field, and macOS permissions.">

*The setup window with example permissions and an empty key field.*

| Use case | How it works |
| --- | --- |
| Push to talk | Hold **Right Ctrl** on Windows or **Right Option** on macOS. Updraft transcribes the recording locally with faster-whisper. |
| Type a request | Press **F9**. Instant commands such as scrolling can run without a planner call. |
| Live voice | Enable **Live** in the menu. Choose OpenAI or Gemini, and select an open microphone or hold-to-talk. Spoken replies are optional. |
| Longer tasks | Choose Claude Code, Anthropic, or OpenAI as your planner. The CLI also supports OpenRouter, Ollama, and OpenAI-compatible endpoints. |
| Stop | Press **Esc twice** or take over with your mouse or keyboard. |

The three modes control how a request reaches your desktop. **Drive** carries out allowed steps. **Dry-run** shows the plan. **Guide** explains and highlights where to act. [Provider setup and settings](docs/USAGE.md)

## Desktop tools over MCP

For a source checkout, register the Python interpreter from the virtual environment with Claude Code. Replace the example path with your checkout's absolute path.

```bash
claude mcp add --scope user updraft -- /absolute/path/updraft/.venv/bin/python -m updraft.mcp_server
```

On Windows, pass `C:\path\to\updraft\.venv\Scripts\python.exe -X utf8 -m updraft.mcp_server` after `--`.

Start with `look` for a text view of the active window and numbered controls. `read_text` reads a field or document. Action tools such as `click` can check an `expect` string against the resulting state. The same safety rules apply to MCP actions. [MCP tool reference](docs/USAGE.md#use-it-from-claude-code)

## Screen, microphone, and controls

- Push-to-talk audio is transcribed on your machine. Planner requests can include the request, the active window's content, and a screenshot. Updraft asks before the first screenshot it shares with a hosted planner.
- Live mode can send microphone audio, screenshots, and visible control information to the selected service. Use **Live listens** to choose when the microphone is sent.
- The action gate checks each command, asks before flagged actions in the default confirmation mode, and blocks password-field access. The panel and local history show what happened.
- Configuration and history are stored under `~/.updraft` by default. Put API keys in the OS credential store or use the environment variables in [`.env.example`](.env.example). [Data and safety details](docs/USAGE.md#safety)

## Build from source

Use Python **3.11+**. Clone the repository, then use the commands for your platform.

```bash
git clone https://github.com/Carl-Xiao128/updraft.git
cd updraft
```

**macOS**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m updraft doctor --ask
.venv/bin/python -m updraft
```

**Windows**

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\updraft-cli.cmd doctor
.\Updraft.cmd
```

On Windows with NVIDIA hardware, `".[dev,gpu]"` adds optional speech acceleration. Windows 11 push-to-talk and macOS OpenAI Live have been exercised on real desktops. Validation of Windows Live and the Windows release package on a real desktop is pending. [Development and test status](docs/DEVELOPMENT.md)

## Development

Run `.venv/bin/python -m pytest tests -q` on macOS or `.venv\Scripts\python.exe -m pytest tests -q` on Windows. The unit suite uses a simulated desktop and local test servers. Include the OS, build version, and reproduction steps when reporting an issue. [Architecture](docs/ARCHITECTURE.md) · [Build and release guide](docs/DEVELOPMENT.md) · [Issues](https://github.com/Carl-Xiao128/updraft/issues)

## License and credits

Updraft's source is available under the [MIT License](LICENSE). Dependencies have their own license terms. [Qt for Python licenses](https://doc.qt.io/qtforpython-6/licenses.html)

Updraft was inspired by OpenAI Skydive and [Freefall](https://github.com/walidboulanouar/freefall).

[GitHub sharing artwork](docs/images/social-preview.png)
