# macOS port plan

Nothing here is built. This is the map for doing it.

## What already runs anywhere

`agent.py`, `grammar.py`, `instant.py`, `safety.py`, `providers.py`,
`config.py`, `i18n.py`, `screen.py` (mss and Pillow), `mcp_server.py`, the Qt
Quick interface (`fx.py`, `*.qml`), speech to text (faster-whisper, CPU or
Metal via another backend), and all unit tests that use `FakeDesktop`.

## What has to be written

| Windows today | macOS equivalent | Notes |
|---|---|---|
| `win.py` input (SendInput) | Quartz `CGEventCreateMouseEvent` / `CGEventCreateKeyboardEvent` (pyobjc) | Needs the Accessibility permission |
| `win.py` keyboard hook (WH_KEYBOARD_LL) | `CGEventTap` | Needs Input Monitoring permission; Right Ctrl is not on every Mac keyboard, pick another default talk key |
| `win.py` front window, process | `NSWorkspace.frontmostApplication`, `CGWindowListCopyWindowInfo` | |
| `win.py` `screen_sample` | `CGDisplayCreateImage` scaled down, or ScreenCaptureKit | Needs Screen Recording permission |
| `win.py` `ChangeWatch` (WinEvents) | `AXObserver` notifications (`AXValueChanged`, `AXFocusedUIElementChanged`, `AXWindowCreated`) | Per application, not global: observe the front app and re-attach when it changes |
| `elements.py` (UI Automation) | Accessibility API: `AXUIElementCopyAttributeValue` over the front app's tree | Roles map: AXButton, AXTextField, AXStaticText…; secure fields are `AXSecureTextField` and must never be read |
| `desktop.open` | `open -a <App>`, `open <url>`, `open <folder>` | Re-do the allow and refuse lists in `safety.py` for macOS (Terminal, osascript, shells) |
| `voice.py` spoken replies (SAPI) | `NSSpeechSynthesizer` or `say` | |
| `fx.py` overlay hidden from capture, DLL policy | `NSWindow.sharingType = .none`; no DLL policy needed | |
| Tray icon (pystray) | pystray works on macOS; check it from a bundled app | |
| Key names (`ctrl+s`) | Map `ctrl` to `cmd` where the instant commands mean the platform shortcut | |
| Credential store | keyring already uses the macOS Keychain | |
| Autostart | A LaunchAgent plist | |

## Suggested order

1. Split `win.py` and `elements.py` behind a small platform package
   (`updraft/platform/windows.py`, `updraft/platform/macos.py`) chosen in
   `desktop.py`. Keep `Desktop`'s methods as the contract; `tests/fakes.py`
   already defines what the agent needs from it.
2. macOS: capture, front window, input. Run `updraft run "scroll down"` in
   dry-run, then drive.
3. Accessibility tree for `elements.py`: snapshot, read, password detection.
4. The tool server then works unchanged (`look`, `expect`, `read_text`).
5. Keyboard tap, voice, tray, interface process.
6. Permissions onboarding: `updraft doctor` should name each missing macOS
   permission (Accessibility, Input Monitoring, Screen Recording, Microphone).
7. Packaging: a signed and notarized `.app`. Without it macOS attributes the
   permissions to the terminal that started Python.

## Known differences to plan for

- Retina screens: points and pixels differ by a scale factor. `screen.py`
  already converts between screen and picture coordinates; the factor must
  enter there once.
- Electron and some cross-platform apps expose a sparse accessibility tree
  until asked (`AXManualAccessibility`).
- CI: add `macos-latest` to the test matrix as soon as step 1 lands, so the
  shared code stays importable on both systems.
