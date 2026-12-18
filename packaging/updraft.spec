# PyInstaller recipe for Updraft: `pyinstaller packaging/updraft.spec` from the checkout.
# macOS: dist/Updraft.app (a menu bar app, no Dock icon).
# Windows: dist/Updraft/Updraft.exe (the tray app) and updraft-cli.exe (the commands).
# On macOS the privacy permissions belong to the app's signature: an unsigned build needs them
# granted again after each rebuild. packaging/build_mac.sh builds and then signs with a certificate
# from your keychain, so every build keeps the same identity.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

root = Path(SPECPATH).parent
sys.path.insert(0, str(root))
from updraft import __version__

mac = sys.platform == "darwin"
icons = root / "packaging" / "icons"
datas = [(str(root / "updraft" / "*.qml"), "updraft"),
         (str(root / "updraft" / "assets" / "updraft.png"), "updraft/assets"),
         (str(root / "LICENSE"), ".")]
datas += collect_data_files("faster_whisper") + collect_data_files("zhconv")
hidden = ["updraft.fx", "updraft.mcp_server", "updraft.live", "updraft.livewire", "updraft.decide",
          "updraft.history", "updraft.overlay_fx", "truststore", "zhconv"]
hidden += (["updraft.platform.macos", "updraft.platform.macos_elements", "pystray._darwin"] if mac else
           ["updraft.platform.windows", "updraft.platform.windows_elements", "pystray._win32", "uiautomation",
            "updraft.overlay", "updraft.capsule", "updraft.panel", "updraft.glow"])

a = Analysis([str(root / "packaging" / "updraft_app.py")], pathex=[str(root)], datas=datas, hiddenimports=hidden,
             excludes=["pytest"])          # history.py needs tkinter on every system
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Updraft", console=False, upx=False,
          icon=None if mac else str(icons / "updraft.ico"))
programs = [exe]
if not mac:
    # A Windows program without a console window cannot print to a terminal, so the commands
    # (doctor, set, run ...) get a second program next to it that can: updraft-cli.exe.
    programs.append(EXE(pyz, a.scripts, [], exclude_binaries=True, name="updraft-cli", console=True, upx=False,
                        icon=str(icons / "updraft.ico")))
coll = COLLECT(*programs, a.binaries, a.datas, name="Updraft", upx=False)
if mac:
    app = BUNDLE(coll, name="Updraft.app", bundle_identifier="app.updraft.Updraft", version=__version__,
                 icon=str(icons / "updraft.icns"),
                 info_plist={
                     "CFBundleDisplayName": "Updraft",
                     "CFBundleShortVersionString": __version__,
                     "LSUIElement": True,                       # lives in the menu bar, not the Dock
                     "LSMinimumSystemVersion": "12.0",
                     "NSHighResolutionCapable": True,
                     "NSMicrophoneUsageDescription": "Updraft listens when you hold the talk key, and the whole time Live is on.",
                 })
