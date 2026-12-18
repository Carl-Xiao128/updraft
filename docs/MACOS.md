# Updraft on macOS

The macOS backend is written and runs. Parts of it have not yet been tried
with the system permissions granted: the list at the end says which.

## Set up

Needs Python 3.11 or newer.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m updraft doctor --ask
```

`doctor --ask` has macOS show its own prompts for what is missing. macOS
gives each permission to the app that starts Python (Terminal, iTerm, your
editor), not to Updraft itself. In System Settings > Privacy & Security turn
that app on under:

| Permission | Needed for |
|---|---|
| Accessibility | sending clicks and keys, reading buttons and fields |
| Input Monitoring | the talk key and Esc twice |
| Screen & System Audio Recording | seeing other programs' windows |

Quit and reopen that app afterwards, then run `doctor` again. The microphone
prompt appears the first time you talk.

## Use it

```bash
.venv/bin/python -m updraft run "scroll down" --mode dry-run   # shows, presses nothing
.venv/bin/python -m updraft                                    # the menu bar app
```

Hold **right Option** to talk, **F9** to type a request, **Esc twice** to stop.
Or turn on Live (`updraft set live true`, or the menu) and just talk; the README's
Live section covers the two services and their keys.
Change keys with `updraft set talk_key "right cmd"`. The menu bar icon has the
same menu as the Windows tray icon; a menu bar manager may tuck a new icon
into its hidden section.

## How it differs from Windows

- `cmd` is written `cmd`, `command` or `win` in the grammar; `option` is `alt`.
  The model is told it is on a Mac and to use cmd shortcuts.
- A program is identified by its bundle id (`com.apple.finder`), which is what
  the safety rules match.
- Positions are points, not pixels. The screen picture is taken at point
  size, so a position in the picture is a position on the screen.
- The interface is always the Qt process (`fx.py`), driven by
  `overlay_fx.FxOverlay` on the AppKit loop. There is no Tk fallback.
- Controls come from the Accessibility API (`platform/macos_elements.py`),
  mapped to the same type names the Windows side uses. Secure text fields are
  never read. Electron and Chromium apps are asked to switch their
  accessibility tree on (`AXManualAccessibility`).
- `open` starts apps from the Applications folders, web addresses and the
  usual home folders. Nothing else.
- Spoken replies use the `say` command.

## Checked on a real Mac (macOS 27, Apple silicon)

- Unit tests pass.
- `doctor` reports each permission and how to fix it.
- A dry-run request end to end; the menu bar app starts and stops with Ctrl+C.
- The glow, capsule, side panel, marks and speech bubble draw correctly.
- The confirm dialog appears; no answer counts as no; only a click on Allow is a yes.
- Without Accessibility, every input call refuses with a message naming the permission.
  The first refusal in a run also opens System Settings on the Accessibility page.
- At start the menu bar app asks macOS for whatever is missing, opens the page of the first
  missing permission and says which ones are missing. The addresses are fixed in
  `platform/macos.py` (`open_settings`); the model still cannot open settings pages itself.
- With the three permissions granted: `doctor` reports them, reads the controls of the
  window in front (99 in an Electron app) and the keyboard hook works.
- One real Live session in drive mode with a real microphone: a click on a numbered control,
  a key combination (`cmd+m`) and opening an app all ran; the Live bar's Stop and Off buttons work.
- Turning Live off closes the side panel.

## Not yet checked (needs the permissions granted)

- Typing, drag and scroll direction; clicks and keys beyond the one session above.
- How complete control reading is in browsers and other apps.
- The talk key and Esc twice arriving through the event tap, in real use.
- Change events (`AXObserver`) arriving after an action.
- The overlay being left out of the screen picture sent to the model.
- The ask box and history window taking and giving back the keyboard.
- Speech to text, spoken replies, more than one display, start at login.
