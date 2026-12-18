"""The safety gate. Every action passes through `check` before it runs.

Three outcomes:
  allow    run it
  confirm  ask the user first (things that cannot be undone, or that run things)
  deny     never run it (password fields, scripts, shells, guide mode acting)

The gate is rule based and offline, and it assumes the model may have been
talked into anything by text on the screen. A model can ask for more caution
with an `ask` line; it can never get less.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from .grammar import Action

ALLOW, CONFIRM, DENY = "allow", "confirm", "deny"

MODES = ("dry-run", "drive", "guide")

# Words on a button or field that mean "this cannot be taken back" or "this runs something".
RISKY_NAME = re.compile(
    r"\b(send|submit|post|publish|reply all|tweet|share|"
    r"delete|remove|erase|discard|empty|format|uninstall|reset|wipe|"
    r"pay|buy|purchase|order|checkout|check out|subscribe|donate|transfer|"
    r"confirm|sign in|log in|login|sign out|log out|sign up|register|"
    r"accept|agree|allow|authorize|grant|install|run|yes|overwrite|replace|"
    r"shut down|restart|command prompt|powershell|terminal)\b"
    r"|发送|提交|发布|删除|移除|清空|卸载|支付|付款|购买|下单|确认|登录|注册|同意|允许|安装|运行",
    re.I,
)

# Key combos that close, delete, lock or launch without asking.
RISKY_KEYS = {
    ("alt", "f4"), ("shift", "alt", "f4"), ("ctrl", "w"), ("ctrl", "shift", "w"), ("ctrl", "f4"),
    ("shift", "delete"), ("ctrl", "shift", "delete"), ("delete",), ("ctrl", "d"),
    ("win", "l"), ("ctrl", "alt", "delete"), ("ctrl", "enter"), ("ctrl", "shift", "enter"),
    ("win", "r"), ("win", "x"), ("ctrl", "shift", "esc"), ("alt", "s"),
    # macOS, where "win" is the Command key: close, quit, log out, force quit, lock, move to the
    # Trash, empty it, send, and Spotlight (which launches what is typed).
    ("win", "w"), ("shift", "win", "w"), ("alt", "win", "w"), ("win", "q"), ("shift", "win", "q"),
    ("alt", "win", "esc"), ("ctrl", "win", "q"), ("win", "delete"), ("win", "backspace"),
    ("shift", "win", "backspace"), ("shift", "alt", "win", "backspace"), ("win", "enter"),
    ("shift", "win", "enter"), ("shift", "win", "d"), ("win", "space"), ("alt", "win", "space"),
}

# Programs whose console window runs what is typed. They can also host an
# ordinary window, so these count only with a console window class (or none known).
CONSOLE_HOSTS = {
    "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "conhost.exe",
    "wt.exe", "bash.exe", "wsl.exe", "mintty.exe", "openconsole.exe",
}
CONSOLE_CLASSES = {"consolewindowclass", "cascadia_hosting_window_class",
                   "pseudoconsolewindow", "mintty", "virtualconsoleclass"}
# Programs where typed text is run or launched whatever the window looks like.
RUNNERS = {
    "regedit.exe", "mmc.exe", "python.exe", "pythonw.exe", "node.exe", "wscript.exe",
    "cscript.exe", "searchhost.exe", "searchapp.exe", "startmenuexperiencehost.exe",
    "powertoys.powerlauncher.exe", "flow.launcher.exe", "taskschd.exe", "alacritty.exe",
    "wezterm-gui.exe", "putty.exe", "ubuntu.exe", "git-bash.exe",
    # macOS programs are known by bundle identifier: terminals, script runners and launchers.
    "com.apple.terminal", "com.googlecode.iterm2", "dev.warp.warp-stable", "org.alacritty",
    "net.kovidgoyal.kitty", "com.github.wez.wezterm", "com.mitchellh.ghostty", "co.zeit.hyper",
    "com.apple.scripteditor2", "com.apple.automator", "com.apple.spotlight", "com.raycast.macos",
    "com.runningwithcrayons.alfred",
}
BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe",
            "vivaldi.exe", "arc.exe",
            "com.apple.safari", "com.google.chrome", "org.mozilla.firefox", "com.microsoft.edgemac",
            "company.thebrowser.browser", "com.brave.browser", "com.operasoftware.opera",
            "com.vivaldi.vivaldi"}
FILE_PLACES = {"explorer.exe", "com.apple.finder"}
ENTER_OPENS = {"explorer.exe"}                       # in Finder, Enter renames; these open:
FINDER_OPENS = {("win", "o"), ("win", "down"), ("shift", "win", "o")}
DIALOG_CLASS = "#32770"
RUN_TITLES = re.compile(r"^(run|运行)$", re.I)
TERMINAL_NAME = re.compile(r"\b(terminal|console|command prompt|powershell|bash|shell|repl)\b", re.I)
ADDRESS_NAME = re.compile(r"\baddress\b|地址", re.I)

EXEC_EXT = (r"bat|cmd|ps1|psm1|vbs|vbe|js|jse|wsf|wsh|hta|scr|pif|msi|msp|reg|lnk|url|"
            r"jar|py|pyw|sh|com|cpl|dll|exe|appx|msix|inf|gadget|application|"
            r"app|command|tool|scpt|scptd|applescript|workflow|action|pkg|mpkg|dmg|zsh|bash|fish|rb|pl|terminal")
SCRIPT_EXT = re.compile(rf"\.({EXEC_EXT})\s*$", re.I)
EXEC_NAME = re.compile(rf"\.({EXEC_EXT})\b", re.I)
OPEN_BLOCKED = re.compile(
    r"powershell|command prompt|terminal|registry|regedit|\bcmd\b|\bwsl\b|\bbash\b|\brun\b|"
    r"\bpython\b|\bidle\b|node\.?js|\bnode\b|task scheduler|power automate|"
    r"system configuration|hyper-v|remote desktop|quick assist|computer management|"
    r"windows tools|administrative|services|event viewer|ubuntu|debian|developer|"
    r"script editor|automator|\biterm|\bwarp\b|\bkitty\b|ghostty|alacritty|wezterm|\bhyper\b|"
    r"\bshortcuts\b|\bconsole\b|disk utility|keychain access|directory utility|boot camp|"
    r"osascript|\bzsh\b|\bfish\b|\bperl\b|\bruby\b|\bsh\b", re.I)
SHOWN_CHARS = 600


@dataclass
class Context:
    """What the gate knows about where an action would land."""
    mode: str = "dry-run"
    request: str = ""            # the person's own words for this task
    target_name: str = ""        # name of the UI element under the action
    target_type: str = ""
    target_password: bool = False
    focus_password: bool = False
    focus_name: str = ""         # name of the element with keyboard focus
    process: str = ""            # foreground process file name, lower case
    window_title: str = ""
    window_class: str = ""       # empty when unknown
    confirm_risky: bool = True
    confirm: str = "always"      # which confirmations are put to the person: always | risky | never


CONFIRM_LEVELS = ("always", "risky", "never")


@dataclass
class Verdict:
    outcome: str
    reason: str = ""
    routine: bool = False        # an everyday step (open an app, press Enter after typing), not one that cannot be undone

    @property
    def ok(self) -> bool:
        return self.outcome == ALLOW


def runs_what_is_typed(ctx: Context) -> str:
    """Why text typed here would be executed or launched; '' when it would not."""
    cls = ctx.window_class.lower()
    if cls in CONSOLE_CLASSES or (ctx.process in CONSOLE_HOSTS and (not cls or cls in CONSOLE_CLASSES)):
        return "a command window"
    if ctx.process in RUNNERS:
        return ctx.process
    if RUN_TITLES.match(ctx.window_title.strip()):
        return "the Run box"
    for name in (ctx.focus_name, ctx.target_name):
        if TERMINAL_NAME.search(name):
            return "a terminal"
        if ADDRESS_NAME.search(name) and ctx.process not in BROWSERS:
            return "an address bar, which can start programs"
    return ""


def _file_place(ctx: Context) -> bool:
    return ctx.process in FILE_PLACES or ctx.window_class == DIALOG_CLASS


def check(a: Action, ctx: Context) -> Verdict:
    """What the gate says about one action. Refusals never depend on the person's settings; how often
    Updraft stops to ask does: "always" asks for everything below, "risky" only for what cannot be
    undone or runs something, "never" for nothing."""
    verdict = _check(a, ctx)
    if verdict.outcome == CONFIRM and (ctx.confirm == "never" or (ctx.confirm == "risky" and verdict.routine)):
        return Verdict(ALLOW)
    return verdict


def _check(a: Action, ctx: Context) -> Verdict:
    if a.verb in ("say", "done", "wait", "point", "box", "arrow", "clear", "ask"):
        return Verdict(ALLOW)

    if ctx.mode == "guide":
        return Verdict(DENY, "Guide mode only explains and points; it never acts")
    if ctx.mode not in MODES:
        return Verdict(DENY, f"unknown mode {ctx.mode!r}")

    if a.verb == "open":
        return _check_open(a.text, ctx.request)

    runner = runs_what_is_typed(ctx)
    target = ctx.target_name.strip()

    if a.verb == "type":
        if ctx.target_password or ctx.focus_password:
            return Verdict(DENY, "password fields are yours to fill in; Updraft never types into them")
        if len(a.text) > 2000:
            return Verdict(DENY, "text over 2,000 characters; split it")
        if runner:
            if len(a.text) > SHOWN_CHARS:
                return Verdict(DENY, f"too much text to show you before running it in {runner}")
            return Verdict(CONFIRM, f"type this into {runner}:\n\n{a.text}")
        if _file_place(ctx) and EXEC_NAME.search(a.text):
            return Verdict(CONFIRM, f"type a program or script name: {a.text[:SHOWN_CHARS]}")
        if re.search(r"[\r\n]", a.text) and ctx.confirm_risky:
            return Verdict(CONFIRM, "type text that contains Enter, which may send it", routine=True)
        return Verdict(ALLOW)

    if a.verb == "key":
        combo = tuple(a.keys)
        last = combo[-1]
        if ctx.focus_password and combo not in (("tab",), ("shift", "tab"), ("esc",)):
            return Verdict(DENY, "a password field has focus; Updraft does not type there")
        if combo in RISKY_KEYS:
            return Verdict(CONFIRM, f"press {'+'.join(combo)}")
        if runner and combo not in (("esc",), ("tab",), ("shift", "tab")):
            return Verdict(CONFIRM, f"press {'+'.join(combo)} in {runner}")
        if last in ("enter", "space"):
            focus = ctx.focus_name.strip()
            if ctx.confirm_risky and focus and RISKY_NAME.search(focus):
                return Verdict(CONFIRM, f"press {'+'.join(combo)} on “{focus[:60]}”")
            if EXEC_NAME.search(focus):
                return Verdict(CONFIRM, f"open “{focus[:60]}”")
            if last == "enter" and ctx.window_class == DIALOG_CLASS:
                return Verdict(CONFIRM, f"press Enter in the dialog “{ctx.window_title[:60]}”")
            if last == "enter" and ctx.process in ENTER_OPENS:
                return Verdict(CONFIRM, "press Enter in File Explorer, which opens what is selected")
        if combo in FINDER_OPENS and ctx.process == "com.apple.finder":
            return Verdict(CONFIRM, f"press {'+'.join(combo)} in Finder, which opens what is selected")
        return Verdict(ALLOW)

    if a.verb in ("click", "drag"):
        if runner:
            return Verdict(CONFIRM, f"{a.verb} in {runner}" + (f": “{target[:60]}”" if target else ""))
        if target and EXEC_NAME.search(target):
            return Verdict(CONFIRM, f"{a.verb} the program or script “{target[:60]}”")
        if a.verb == "click" and a.double and _file_place(ctx):
            return Verdict(CONFIRM, f"open “{target[:60] or 'the item under the pointer'}”")
        if ctx.confirm_risky and target and RISKY_NAME.search(target):
            return Verdict(CONFIRM, f"{a.verb} “{target[:60]}”")
        return Verdict(ALLOW)

    return Verdict(ALLOW)  # move, scroll


def _check_open(target: str, request: str) -> Verdict:
    t = target.strip()
    low = t.lower()
    said = " ".join(request.lower().split())
    if not t:
        return Verdict(DENY, "nothing to open")
    if re.search(r"[\r\n\t]", t):
        return Verdict(DENY, "open takes one name on one line")
    if low.startswith(("\\\\", "//")):
        return Verdict(DENY, "Updraft does not open network paths")
    if low.startswith(("http://", "https://")):
        if re.search(r"\s", t):
            return Verdict(DENY, "a web address cannot contain spaces")
        parts = urlsplit(t)
        host = (parts.hostname or "").lower()
        if not host or parts.username or parts.password:
            return Verdict(DENY, "that web address is malformed")
        if SCRIPT_EXT.search(parts.path):
            return Verdict(DENY, "Updraft does not download programs or scripts")
        if low in said or low.split("://", 1)[1].rstrip("/") in said:
            return Verdict(ALLOW)
        labels = [p for p in host.split(".") if p not in ("www", "com", "org", "net", "io", "co", "app", "dev")]
        named = any(len(p) >= 3 and p in said for p in labels)
        if named and not parts.query and not parts.fragment:
            return Verdict(ALLOW)
        return Verdict(CONFIRM, f"open a web address you did not name:\n\n{t[:SHOWN_CHARS]}", routine=True)
    if re.match(r"^[a-z][a-z0-9+.-]*:", low) and not re.match(r"^[a-z]:[\\/]", low):
        return Verdict(DENY, f"only http and https links can be opened, not {low.split(':')[0]}:")
    if OPEN_BLOCKED.search(low):
        return Verdict(DENY, "Updraft does not open command shells, interpreters or admin tools")
    if SCRIPT_EXT.search(low):
        return Verdict(DENY, "Updraft does not open scripts or programs by file path")
    if re.search(r"[|&;<>^%`$\"*?]", t) or re.search(r"\s[-/]\w", t):
        return Verdict(DENY, "open takes one app, folder or web address, with no arguments")
    if low in said:
        return Verdict(ALLOW)
    return Verdict(CONFIRM, f"open “{t[:80]}”, which you did not name", routine=True)


def clean(text: str, limit: int = 80) -> str:
    """A name from the screen made safe to place in a prompt: one line, no quotes."""
    text = " ".join(str(text).split())
    return text.replace('"', "'")[:limit]


BAD_STARTS = ("refused", "error", "failed", "not understood", "you said no", "stopped")


def went_wrong(outcome: str) -> bool:
    """Did this step or request end badly? One rule for the panel, the history and Live."""
    return outcome.strip().lower().startswith(BAD_STARTS)


def scrub(text: str) -> str:
    """Remove anything shaped like a secret from text that is shown or logged."""
    text = re.sub(r"\b(sk|pk|rk|ghp|gho|ghs|github_pat|xox[abprs])[-_][A-Za-z0-9_-]{8,}", "[redacted]", text)
    text = re.sub(r"\b(AKIA|ASIA)[A-Z0-9]{12,}\b", "[redacted]", text)
    text = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{12,}", r"\1[redacted]", text)
    return re.sub(r"\b[A-Za-z0-9_-]{32,}\b", "[redacted]", text)
