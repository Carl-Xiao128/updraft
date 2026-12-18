# Handoff: how Updraft got here

A record of the first development session (December 2026, on Windows), written
so work can continue on another machine without the original conversation.
Read it together with `ARCHITECTURE.md`, `DEVELOPMENT.md` and `MACOS.md`.

## Where it started

The request was to build something like OpenAI Skydive and the open-source
Freefall for a Windows PC. Updraft is original code. Freefall's installer was
not used.

## What was built, in order

1. **Core agent**: observe, plan, act loop; line grammar; rule-based safety
   gate; providers (Anthropic API, Claude CLI, OpenAI-compatible, demo);
   dry-run, drive and guide modes; tray app; hold-to-talk and tap-to-type.
2. **Claude CLI as the model**: uses the signed-in Claude plan, no API key.
   Default on the development PC: `claude-cli:opus`, drive mode.
3. **Session memory**: follow-up requests see what was done before.
4. **Simplified Chinese**: speech output converted to Simplified; a live
   record of speech, actions and replies (`updraft watch`, `transcript.log`).
5. **Side panel** on the right edge (stays 60 s), **edge glow**, **history
   window** with every session.
6. **Larger speech model** (`large-v3-turbo` on the GPU), autostart at sign-in.
7. **Interface language switch** (zh / en).
8. **GPU interface process** (Qt Quick) for smooth animation, replacing Tk for
   the capsule, marks, confirm dialog and history; Tk remains the fallback.
9. **Fixes**: "Bad Image" pop-ups from overlay tools (RTSS, NVIDIA) refused by
   the DLL policy; frame stalls from irregular vsync; the pointer dot was
   turned off by default because the owner found it superfluous.
10. **Speed work**: measured the whole pipeline, pre-warmed the CLI process,
    replaced fixed waits with screen-change detection, faster clicks.
    Calculator task: median 11.9 s before, 6.5 s after.
11. **MCP tool server**, registered in Claude Code.
12. **Verification without screenshots**: text-first `look`, change summary
    after each action, `expect` read-back, `read_text`, system change events.
    Calculator 12 x 34: six clicks plus confirmed result in 1.62 s, no picture.
13. **Repository**: pushed to GitHub with docs and CI.

## Decisions and why

- **Python stays.** Measurements showed the model wait dominates (about 1.4 s
  a round); local work is 0.1 to 0.3 s a step. A Rust rewrite would not move
  the total.
- **Read state, do not look at pictures.** Research (UFO2, Playwright MCP
  snapshots, "Screenshots Are Not State", OpenComputer, OSWorld-Human) and our
  own measurements agree: reading the target control back is faster and more
  reliable than judging screenshots. Events alone are not enough (the
  calculator sends none), and whole accessibility trees are slow on big apps,
  so only the relevant part is read.
- **The safety gate is code.** Prompts can be talked around; rules cannot.
- **The interface runs in its own process**, so animation never waits for the
  agent, and a crash there does not stop the agent.
- **Hand-written MCP server** over stdio: small, no extra dependency, and all
  calls pass through the same gate.

## What the owner wants next

- **macOS support**, developed on the Mac (see `MACOS.md`).
- **A release** later (installer, signing; licence not chosen yet).
- **Use on the whole computer, not only web pages.** Games and other programs
  that draw their own interface need the picture path: capture only changed
  regions and recognise text and icons locally. Not built.
- **A card game among friends with play chips** was mentioned as a use case.
  Which platform it runs on (web page or desktop client) decides the
  technique; still open. Real-money play is out of scope.
- General preference: fast and stable end to end, no superfluous interface
  elements, answers in Simplified Chinese.

## Open items

- Not verified: real voice end to end after the last changes, autostart after
  a reboot, drag and scroll through the tool server, browsers and Office apps
  with the read-back path, more than one monitor.
- Reading window state returns text shown in the window (up to 300 characters
  of the focused control). Consider a setting to limit this per app.
- CI warns that the GitHub actions used target an old Node version; update
  `actions/checkout` and `actions/setup-python` when newer majors exist.

## Starting on the Mac

```
git clone https://github.com/Carl-Xiao128/updraft.git
cd updraft
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m pytest tests -q
```

Some tests may fail on macOS at first because `win.py` uses Windows calls at
import time. Making the shared code import cleanly on macOS is step 1 of
`MACOS.md` (the platform split), and adding `macos-latest` to CI keeps it so.
