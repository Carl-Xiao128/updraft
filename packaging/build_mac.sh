#!/bin/sh
# Builds dist/Updraft.app and signs it with the local certificate when there is one
# (packaging/make_signing_identity.sh). Signed builds keep one identity, so macOS keeps the
# permissions you granted. Run from the checkout:  sh packaging/build_mac.sh [--distpath DIR]
set -eu
cd "$(dirname "$0")/.."
NAME="${UPDRAFT_SIGN_IDENTITY:-Updraft Local Signing}"
DIST=dist
[ "${1:-}" = "--distpath" ] && DIST="$2"
PY=.venv/bin/python; [ -x "$PY" ] || PY=python3
"$PY" -m PyInstaller --noconfirm --log-level ERROR --distpath "$DIST" packaging/updraft.spec
APP="$DIST/Updraft.app"
if security find-certificate -c "$NAME" >/dev/null 2>&1; then
    # PyInstaller's own signing wants Apple's timestamp service and the hardened runtime; a local certificate has neither.
    codesign --force --deep --sign "$NAME" "$APP"
    codesign --verify --deep --strict "$APP"
    echo "signed with: $NAME"
else
    echo "not signed: no certificate named '$NAME' (sh packaging/make_signing_identity.sh makes one)"
fi
echo "built: $APP"
