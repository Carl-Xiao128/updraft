# Development

## Set up

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev,gpu]"     # drop gpu without an NVIDIA card
.venv\Scripts\python.exe -m pytest tests -q
```

Run from source: `Updraft.cmd` (tray app), `updraft-cli.cmd <command>`.
Use `python -X utf8` when a script prints Chinese.

## Tests

| What | Command | Touches the real desktop? |
|---|---|---|
| Unit tests (fake desktop, fake servers) | `python -m pytest tests -q` | No |
| Live check on a small test window | `python tests\live_check.py` | Yes, moves the mouse |

`tests/fakes.py` holds `FakeDesktop`. New behaviour gets a test against it;
anything that depends on real Windows behaviour also gets a live check and a
note of what was measured.

## Timing Live

`.venv/bin/python tests/live_timing.py gemini 3` (or `openai`) speaks two recorded requests to the
real service and prints, in seconds after the last sound, when the turn ended, when the model
called a tool and when the desktop was first touched. macOS only (it uses `say`), fake desktop,
a few thousand tokens per run. Use it before and after any change to the prompt, the pause
(`live_silence_ms`) or what is sent when speech starts.

## Building the app

```
pip install -e ".[dev,build]"
pyinstaller --noconfirm packaging/updraft.spec
```

macOS: `dist/Updraft.app` (about 340 MB, a menu bar app with no Dock icon). Drag it to
Applications. Windows: `dist\Updraft\Updraft.exe` and `updraft-cli.exe`; the same recipe, not yet built or tried there.

- The app is one program. `Updraft` alone starts the menu bar app; `Updraft doctor`, `Updraft set ...`
  work as with `python -m updraft`; `--fx` and `--mcp` start its interface process and the tool server.
  Run them as `dist/Updraft.app/Contents/MacOS/Updraft doctor`.
- **Signing on your own Mac.** macOS ties Accessibility, Input Monitoring, Screen Recording and the
  microphone to the app's signature, and an unsigned build is a new app every time, so the
  permissions must be granted again after each rebuild. To keep them:
  `sh packaging/make_signing_identity.sh` once (a self-signed certificate in your login keychain),
  then build with `sh packaging/build_mac.sh`, which signs after building. Every build then has the
  same identity. Grant the permissions once more after the first signed build. This is not an Apple
  Developer ID: other Macs still see an app from an unidentified developer, and the release
  workflow's builds stay unsigned.
- **Keys.** The app does not see the checkout's `.env`. Put keys in `~/.updraft/.env` or the
  credential store (`Updraft key set openai`).
- An app started from Finder has a short search path, so `claude` is also looked for in the usual
  install folders (`~/.local/bin`, `/opt/homebrew/bin`, ...).

## Releasing

1. Set the new version in `updraft/__init__.py` and `pyproject.toml`, and commit.
2. Tag that commit and push the tag: `git tag v0.2.0 && git push origin v0.2.0`.

`.github/workflows/release.yml` then runs the tests and the build on a Mac and a Windows
machine and attaches `Updraft-<version>-macos-arm64.dmg` and `Updraft-<version>-windows-x64.zip`
to a GitHub release. It refuses a tag that does not match the version in the code. "Run workflow"
on the Actions page builds both without releasing (once the workflow is on the default branch);
the files are kept 14 days as run artifacts.

The Windows zip holds `Updraft.exe` (the tray app, no console window) and `updraft-cli.exe`
(the commands: `updraft-cli doctor`). Both builds are unsigned, and the Windows one has not been run.

CI runs the unit tests on Windows and macOS for every push
(`.github/workflows/tests.yml`). On macOS they import the macOS backend; the tests themselves use the
fake desktop, so they need no permissions.

## Useful switches

| Environment variable | Effect |
|---|---|
| `UPDRAFT_HOME` | Use another folder instead of `~/.updraft` |
| `UPDRAFT_FX_NO_FOCUS=1` | Interface windows never take the keyboard (for tests while typing) |
| `UPDRAFT_FX_STATS=1` | Print frame statistics when the interface process exits |
| `UPDRAFT_FX_TRACE=1` | Dump a stack trace if the interface process hangs at start |

## Things learned the hard way

- **Frame pacing.** Windows' vsync signal arrived in irregular bursts on the
  development machine, so the interface process sets `QSG_NO_VSYNC=1` and paces
  animations by timer.
- **Overlay tools.** Screen overlays (RTSS, NVIDIA) inject DLLs into GPU
  windows. `fx.py` preloads Qt, then allows only Microsoft-signed DLLs, and
  sets `SetErrorMode` so refused DLLs do not raise "Bad Image" boxes. The
  stricter extension-point policy breaks the Chinese input method: do not use it.
- **QML.** `property var data` shadows a Window's children (use another name).
  A `MultiEffect` mask needs `maskThresholdMin: 0.5; maskSpreadAtMin: 1.0`.
- **Where time goes.** The model wait dominates. Measured: speech to text
  0.2–0.3 s, capture 0.17 s, elements 0.1 s, a click 0.1 s, one model round
  about 1.4 s through the Claude CLI (0.55 s of that is CLI start, removed by
  pre-warming a process when the talk key goes down). Image size and model
  choice barely moved the total. A rewrite in a faster language is not where
  the time is.
- **Settling.** Fixed waits were replaced by "the screen changed and then
  stayed alike for three looks". Spinners never stop, so the comparison has a
  tolerance.
- **Events are not enough.** Some apps (the Windows calculator) send no
  accessibility events for button presses. Confirm results by reading state.

## Releasing

Not set up yet. The plan:

1. Bump `version` in `pyproject.toml`, tag `vX.Y.Z`.
2. Build a Windows bundle (PyInstaller or Briefcase) that includes Python,
   PySide6 and the QML files; the speech model downloads on first use.
3. Sign the executable. Unsigned builds trigger SmartScreen warnings, and the
   project's own DLL policy only trusts signed code.
4. Attach the bundle to a GitHub release from a tag-triggered workflow.

Before a public release: choose a licence, and review the dependency licences
(PySide6 is LGPL).

## Conventions

- Plain names and docstrings that say why. No abbreviations in messages shown
  to people.
- Everything the agent does to the system goes through `desktop.py`. Do not
  call a backend in `platform/` from `agent.py`.
- Only `platform/__init__.py` asks which system this is. A name added to one
  backend is added to all of them and to the contract test in `test_core.py`.
- Any new action must pass through the safety gate, and gets a test that the
  gate can refuse it.
- Never read or log password field contents, API keys or typed text.
