"""The history: every request with its actions, replies and result, kept on
this PC in ~/.updraft/history.jsonl, and a window to browse it by session.
"""
from __future__ import annotations

from .i18n import L  # noqa: E402

import json
import time
import tkinter as tk
from tkinter import ttk

from . import config
from .safety import scrub

BG, SIDE, CARD = "#0e1016", "#141720", "#1b1f2b"
TEXT, DIM, LINE = "#eef0f5", "#7d8597", "#2a2e3a"
C_YOU, C_STEP, C_SAY, C_OK, C_BAD, C_WARN = "#7aa2ff", "#39d0b8", "#ffd666", "#52c41a", "#ff5c5c", "#ffb000"
CN, MONO = "Microsoft YaHei UI", "Consolas"


def path():
    return config.HOME / "history.jsonl"


class Recorder:
    """Collects one request's events and appends a finished record to the file."""

    def __init__(self) -> None:
        self.session = int(time.time())       # changes when a new session starts
        self._cur: dict | None = None
        self.on_saved = None                  # called after each record is written

    def new_session(self) -> None:
        self.session = int(time.time())

    def event(self, kind: str, text: str) -> None:
        text = scrub(" ".join(text.split()))
        if kind == "you":
            mode = ""
            if text.startswith("[") and "]" in text:
                mode, text = text[1:text.index("]")], text[text.index("]") + 1:].strip()
            self._cur = {"t": time.time(), "session": self.session, "mode": mode, "request": text,
                         "steps": [], "said": [], "ok": None, "summary": "", "seconds": 0.0}
        elif self._cur is None:
            return
        elif kind == "step":
            self._cur["steps"].append(text)
        elif kind == "say":
            self._cur["said"].append(text)
        elif kind == "result":
            rec, self._cur = self._cur, None
            rec["ok"] = text.startswith("ok")
            rec["summary"] = text.split(": ", 1)[-1]
            rec["seconds"] = round(time.time() - rec["t"], 1)
            try:
                path().parent.mkdir(parents=True, exist_ok=True)
                with open(path(), "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            except OSError:
                return
            if self.on_saved:
                try:
                    self.on_saved()
                except Exception:
                    pass


def load() -> list[dict]:
    out = []
    try:
        with open(path(), encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    if isinstance(r, dict) and "request" in r:
                        out.append(r)
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def clear() -> None:
    try:
        path().unlink()
    except OSError:
        pass


def sessions(records: list[dict]) -> list[tuple[int, list[dict]]]:
    """Records grouped by session, newest session first, requests oldest first inside."""
    groups: dict[int, list[dict]] = {}
    for r in records:
        groups.setdefault(r.get("session", 0), []).append(r)
    return sorted(groups.items(), key=lambda kv: (kv[1][0]["t"], kv[0]), reverse=True)


def as_text(records: list[dict]) -> str:
    lines = []
    for sid, recs in reversed(sessions(records)):
        lines.append(f"== {L('会话', 'Session')} {time.strftime('%Y-%m-%d %H:%M', time.localtime(recs[0]['t']))} · {len(recs)} ==")
        for r in recs:
            mark = "✓" if r.get("ok") else "✕"
            lines.append(f"{time.strftime('%H:%M:%S', time.localtime(r['t']))} {mark} [{r.get('mode', '')}] {r['request']}")
            lines += [f"      {s}" for s in r.get("steps", [])]
            lines += [f"    > {s}" for s in r.get("said", [])]
            lines.append(f"    = {r.get('summary', '')}  ({r.get('seconds', 0)} s)")
    return "\n".join(lines)


def _rrect(cv, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2,
           x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


def _key(r: dict) -> tuple:
    return (r["t"], r["request"])


def _is_bad(outcome: str) -> bool:
    return outcome.lower().startswith(("refused", "error", "not understood", "you said no", "stopped"))


MODE_COLOR = {"drive": C_STEP, "dry-run": "#9aa3b5", "guide": "#b37feb"}
ACCENT = [(57, 208, 184), (122, 162, 255), (179, 127, 235), (255, 122, 182), (255, 196, 96), (57, 208, 184)]
HEAD_H = 176


class HistoryWindow:
    """A normal window (not click-through): a glowing header with totals, request
    cards grouped by session on the left, and the chosen request as a timeline on the right."""

    def __init__(self, root: tk.Tk, on_front=None) -> None:
        self.root, self.on_front = root, on_front
        self.win: tk.Toplevel | None = None
        self.records: list[dict] = []
        self.cards: list[tuple[int, int, dict]] = []      # (y1, y2, record) in the left list
        self.selected_t: float | None = None
        self._hover = -1
        self._bg = self._strip = None

    # ---------------------------------------------------------------- build

    def show(self) -> None:
        if self.win is not None and self.win.winfo_exists():
            self.refresh()
            self._front()
            return
        import tkinter.font as tkfont
        w = self.win = tk.Toplevel(self.root)
        w.title(L("Updraft 历史记录", "Updraft history"))
        w.configure(bg=BG)
        w.attributes("-alpha", 0.0)
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        ww, wh = min(1240, sw - 200), min(820, sh - 160)
        w.geometry(f"{ww}x{wh}+{(sw - ww) // 2}+{(sh - wh) // 2}")
        w.minsize(860, 520)
        self.f_title = tkfont.Font(family=CN, size=11, weight="bold")
        self.query = tk.StringVar()

        self.head = tk.Canvas(w, height=HEAD_H, bg=BG, highlightthickness=0)
        self.head.pack(fill="x")
        self.search = tk.Entry(self.head, textvariable=self.query, bg="#1b2030", fg=TEXT, insertbackground=TEXT,
                               relief="flat", font=(CN, 11), width=26)
        self.query.trace_add("write", lambda *a: self.refresh())

        body = tk.Frame(w, bg=BG)
        body.pack(fill="both", expand=True)
        self.left = tk.Canvas(body, width=450, bg=BG, highlightthickness=0, yscrollincrement=1)
        self.left.pack(side="left", fill="y")
        tk.Frame(body, bg=LINE, width=1).pack(side="left", fill="y")
        self.right = tk.Canvas(body, bg="#11131b", highlightthickness=0, yscrollincrement=1)
        self.right.pack(side="left", fill="both", expand=True)
        self.thumbs = {}
        for cv in (self.left, self.right):
            thumb = tk.Frame(cv, bg="#3a4158", width=4)
            self.thumbs[cv] = thumb
            cv.configure(yscrollcommand=lambda a, b, cv=cv: self._thumb(cv, float(a), float(b)))
            cv.bind("<MouseWheel>", lambda e, cv=cv: self._wheel(cv, e))
        self.left.bind("<Button-1>", self._click)
        self.left.bind("<Motion>", self._motion)
        self.left.bind("<Leave>", lambda e: self._set_hover(-1))
        self.head.bind("<Button-1>", self._head_click)
        self.head.bind("<Configure>", lambda e: self._draw_head())
        self.right.bind("<Configure>", lambda e: self._draw_detail())
        w.bind("<Escape>", lambda e: w.destroy())
        w.bind("<F5>", lambda e: self.refresh())
        w.bind("<Up>", lambda e: self._step(-1))
        w.bind("<Down>", lambda e: self._step(1))
        self._images(sw)
        self._dark_frame()
        self.refresh()
        self._front()
        self._opened = time.monotonic()
        self._animate()

    def _dark_frame(self) -> None:
        try:
            import ctypes
            from ctypes import wintypes as wt
            self.win.update_idletasks()
            user32 = ctypes.WinDLL("user32")
            user32.GetParent.argtypes = (wt.HWND,)
            user32.GetParent.restype = wt.HWND
            hwnd = user32.GetParent(self.win.winfo_id()) or self.win.winfo_id()
            dwm = ctypes.WinDLL("dwmapi")
            for attr, value in ((20, 1), (35, 0x0016100E), (34, 0x00453A33)):   # dark, caption and border colour
                dwm.DwmSetWindowAttribute(wt.HWND(hwnd), attr, ctypes.byref(ctypes.c_int(value)), 4)
        except Exception:
            pass

    def _images(self, width: int) -> None:
        try:
            import numpy as np
            from PIL import Image, ImageTk
            h = HEAD_H
            y, x = np.mgrid[0:h, 0:width].astype("float32")
            img = np.broadcast_to(np.array([14, 16, 22], dtype="float32"), (h, width, 3)).copy()
            for cx, cy, rad, col in ((width * 0.12, -40, 520, (30, 150, 135)), (width * 0.55, -80, 620, (70, 95, 210)),
                                     (width * 0.95, -20, 480, (190, 80, 150))):
                d = np.sqrt((x - cx) ** 2 + ((y - cy) * 1.6) ** 2) / rad
                img += (np.clip(1 - d, 0, 1) ** 2)[..., None] * np.array(col, dtype="float32") * 0.5
            img *= (1 - 0.35 * np.clip((y - h * 0.55) / (h * 0.45), 0, 1))[..., None]     # settle into the body
            self._bg = ImageTk.PhotoImage(Image.fromarray(np.clip(img, 0, 255).astype("uint8")), master=self.win)
            n = len(ACCENT) - 1
            t = np.linspace(0, n * 2, width, endpoint=False) % n
            i = t.astype(int)
            f = (t - i)[:, None]
            a = np.array(ACCENT, dtype="float32")
            row = a[i] * (1 - f) + a[i + 1] * f
            strip = np.tile(np.concatenate([row, row])[None, :, :], (3, 1, 1))
            self._strip = ImageTk.PhotoImage(Image.fromarray(strip.astype("uint8")), master=self.win)
            self._strip_w = width
        except Exception:
            self._bg = self._strip = None

    def _animate(self) -> None:
        if self.win is None or not self.win.winfo_exists():
            return
        now = time.monotonic()
        t = min(1.0, (now - self._opened) / 0.22)
        if t < 1.0 or self.win.attributes("-alpha") < 1.0:
            self.win.attributes("-alpha", t)
        if self._strip:
            self.head.coords("strip", -int((now * 90) % self._strip_w), 0)
        self.win.after(33, self._animate)

    def _front(self) -> None:
        self.win.deiconify()
        self.win.lift()
        if self.on_front:
            try:
                self.on_front(self.win)
            except Exception:
                pass

    # ---------------------------------------------------------------- scrolling

    def _thumb(self, cv, a: float, b: float) -> None:
        thumb = self.thumbs[cv]
        if b - a >= 0.999:
            thumb.place_forget()
        else:
            thumb.place(relx=1.0, x=-7, rely=a, relheight=max(0.04, b - a), anchor="ne")

    def _wheel(self, cv, e) -> None:
        if cv.yview() != (0.0, 1.0):
            cv.yview_scroll(int(-e.delta / 120 * 60), "units")

    # ---------------------------------------------------------------- data

    def refresh(self) -> None:
        if self.win is None or not self.win.winfo_exists():
            return
        q = self.query.get().strip().lower()
        self.all = load()
        self.records = [r for r in self.all if q in json.dumps(r, ensure_ascii=False).lower()] if q else self.all
        times = {_key(r) for r in self.records}
        if self.selected_t not in times:
            self.selected_t = max(times) if times else None
        self._draw_head()
        self._draw_list()
        self._draw_detail()

    def _current(self):
        for r in self.records:
            if _key(r) == self.selected_t:
                return r
        return None

    def _step(self, d: int) -> None:
        order = [r for _, _, r in self.cards]
        if not order:
            return
        cur = self._current()
        i = order.index(cur) if cur in order else 0
        self._select(order[max(0, min(len(order) - 1, i + d))])

    def _select(self, r: dict) -> None:
        self.selected_t = _key(r)
        self._draw_list(keep_scroll=True)
        self._draw_detail()
        for y1, y2, rec in self.cards:               # keep the chosen card in view
            if rec is r:
                top = self.left.canvasy(0)
                h = self.left.winfo_height()
                if y1 < top:
                    self.left.yview_scroll(int(y1 - top - 8), "units")
                elif y2 > top + h:
                    self.left.yview_scroll(int(y2 - top - h + 8), "units")

    # ---------------------------------------------------------------- header

    def _draw_head(self) -> None:
        cv = self.head
        cv.delete("all")
        w = max(cv.winfo_width(), 860)
        if self._bg:
            cv.create_image(0, 0, image=self._bg, anchor="nw")
        if self._strip:
            cv.create_image(0, 0, image=self._strip, anchor="nw", tags="strip")
        title = cv.create_text(28, 30, text=L("历史记录", "History"), font=(CN, 19, "bold"), fill=TEXT, anchor="w")
        cv.create_text(cv.bbox(title)[2] + 14, 34, text="U P D R A F T", font=("Segoe UI", 9, "bold"), fill="#8f98ad", anchor="w")
        recs = self.records
        n = len(recs)
        ok = sum(1 for r in recs if r.get("ok"))
        steps = sum(len(r.get("steps", [])) for r in recs)
        secs = sum(float(r.get("seconds", 0) or 0) for r in recs)
        took = f"{secs:.0f} " + L("秒", "s") if secs < 120 else f"{secs / 60:.1f} " + L("分钟", "min")
        stats = [(L("会话", "Sessions"), str(len(sessions(recs))), C_YOU), (L("请求", "Requests"), str(n), TEXT),
                 (L("成功率", "Success"), f"{round(100 * ok / n)}%" if n else "–", C_OK if n and ok == n else C_SAY),
                 (L("操作步数", "Actions"), str(steps), C_STEP), (L("总用时", "Total time"), took, "#b37feb")]
        x = 28
        for label, value, colour in stats:
            _rrect(cv, x, 66, x + 172, 148, 14, fill="#171b28", outline="#2a3044")
            cv.create_rectangle(x + 16, 82, x + 19, 98, fill=colour, outline="")
            cv.create_text(x + 28, 90, text=label, font=(CN, 9), fill="#9aa3b5", anchor="w")
            cv.create_text(x + 16, 124, text=value, font=(CN, 19, "bold"), fill=colour, anchor="w")
            x += 186
        # search and buttons, right-aligned
        self.buttons = []
        bx = w - 28
        for label, cmd, colour in ((L("清空历史", "Clear history"), self._clear, "#ff9c9c"), (L("刷新", "Refresh"), self.refresh, TEXT)):
            bw = 30 + self.f_title.measure(label)
            _rrect(cv, bx - bw, 16, bx, 46, 14, fill="#1b2030", outline="#2f3650")
            cv.create_text(bx - bw // 2, 31, text=label, font=(CN, 10), fill=colour)
            self.buttons.append((bx - bw, 16, bx, 46, cmd))
            bx -= bw + 10
        _rrect(cv, bx - 300, 16, bx, 46, 14, fill="#1b2030", outline="#2f3650")
        cv.create_text(bx - 284, 31, text=L("搜索", "Search"), font=(CN, 9), fill=DIM, anchor="w")
        cv.create_window(bx - 232, 31, window=self.search, anchor="w", width=218, height=24)
        if self.query.get().strip():
            cv.create_text(w - 28, 108, text=L(f"已筛选：{n} / {len(self.all)} 条", f"Filtered: {n} of {len(self.all)}"), font=(CN, 10), fill=C_SAY, anchor="e")
        cv.create_line(0, HEAD_H - 1, w, HEAD_H - 1, fill=LINE)

    def _head_click(self, e) -> None:
        for x1, y1, x2, y2, cmd in getattr(self, "buttons", []):
            if x1 <= e.x <= x2 and y1 <= e.y <= y2:
                cmd()
                return

    # ---------------------------------------------------------------- list

    def _fit(self, text: str, width: int) -> str:
        if self.f_title.measure(text) <= width:
            return text
        while text and self.f_title.measure(text + "…") > width:
            text = text[:-1]
        return text + "…"

    def _draw_list(self, keep_scroll: bool = False) -> None:
        cv = self.left
        at = cv.canvasy(0) if keep_scroll else 0
        cv.delete("all")
        self.cards = []
        w = int(cv["width"])
        y = 14
        if not self.records:
            cv.create_text(w // 2, 80, text=L("没有记录", "No history yet") if not self.query.get().strip() else L("没有匹配的记录", "Nothing matches"),
                           font=(CN, 11), fill=DIM)
        for sid, recs in sessions(self.records):
            when = time.strftime("%m-%d  %H:%M", time.localtime(recs[0]["t"]))
            cv.create_text(22, y + 8, text=L("会话", "Session") + f"  {when}", font=(CN, 9, "bold"), fill="#9aa3b5", anchor="w")
            cv.create_text(w - 22, y + 8, text=L(f"{len(recs)} 条", f"{len(recs)} requests"), font=(CN, 9), fill=DIM, anchor="e")
            y += 28
            for r in reversed(recs):
                i = len(self.cards)
                chosen = _key(r) == self.selected_t
                ok = bool(r.get("ok"))
                colour = C_OK if ok else C_BAD
                _rrect(cv, 12, y, w - 14, y + 60, 14, fill="#232a42" if chosen else "#161a26",
                       outline="#4a5a94" if chosen else "#222838", tags=(f"card{i}",))
                if chosen:
                    cv.create_rectangle(12, y + 14, 15, y + 46, fill=C_YOU, outline="")
                cv.create_oval(28, y + 16, 38, y + 26, fill=colour, outline="")
                cv.create_text(50, y + 21, text=self._fit(r["request"], w - 84), font=self.f_title, fill=TEXT, anchor="w")
                mode = r.get("mode") or ""
                cv.create_text(50, y + 43, text=time.strftime("%H:%M:%S", time.localtime(r["t"])), font=(MONO, 9),
                               fill=DIM, anchor="w")
                cv.create_text(118, y + 43, text=mode.upper(), font=("Segoe UI", 8, "bold"),
                               fill=MODE_COLOR.get(mode, DIM), anchor="w")
                cv.create_text(w - 30, y + 43, text=L(f"{len(r.get('steps', []))} 步  ·  {r.get('seconds', 0)} 秒", f"{len(r.get('steps', []))} steps  ·  {r.get('seconds', 0)} s"),
                               font=(CN, 9), fill=DIM, anchor="e")
                self.cards.append((y, y + 60, r))
                y += 68
            y += 10
        cv.configure(scrollregion=(0, 0, w, max(y + 8, cv.winfo_height())))
        cv.yview_moveto(0)
        if at:
            cv.yview_scroll(int(at), "units")
        self._hover = -1

    def _hit(self, e) -> int:
        y = self.left.canvasy(e.y)
        for i, (y1, y2, _) in enumerate(self.cards):
            if y1 <= y <= y2:
                return i
        return -1

    def _click(self, e) -> None:
        i = self._hit(e)
        if i >= 0:
            self._select(self.cards[i][2])

    def _motion(self, e) -> None:
        self._set_hover(self._hit(e))

    def _set_hover(self, i: int) -> None:
        if i == self._hover:
            return
        for j, lit in ((self._hover, False), (i, True)):
            if 0 <= j < len(self.cards) and _key(self.cards[j][2]) != self.selected_t:
                self.left.itemconfigure(f"card{j}", fill="#1c2233" if lit else "#161a26")
        self._hover = i
        self.left.configure(cursor="hand2" if i >= 0 else "")

    # ---------------------------------------------------------------- detail

    def _draw_detail(self) -> None:
        if self.win is None or not self.win.winfo_exists():
            return
        cv = self.right
        cv.delete("all")
        w = max(cv.winfo_width(), 400)
        r = self._current()
        if r is None:
            cv.create_text(w // 2, 120, text=L("按住右 Ctrl 说话，或按 F9 输入，记录会出现在这里。", "Hold Right Ctrl to talk, or press F9 to type. Your requests will show up here."),
                           font=(CN, 11), fill=DIM)
            cv.configure(scrollregion=(0, 0, w, cv.winfo_height()))
            return
        x0, wrap = 40, w - 96

        def text(x, y, s, font, fill, width=wrap):
            item = cv.create_text(x, y, text=s, font=font, fill=fill, anchor="nw", width=width)
            return cv.bbox(item)[3]

        # chips
        x, y = x0, 30
        ok = bool(r.get("ok"))
        mode = r.get("mode") or ""
        chips = [(L("✓ 完成", "✓ Done") if ok else L("✕ 未完成", "✕ Not finished"), C_OK if ok else C_BAD), (mode.upper(), MODE_COLOR.get(mode, DIM)),
                 (time.strftime("%Y-%m-%d  %H:%M:%S", time.localtime(r["t"])), "#9aa3b5"),
                 (f"{r.get('seconds', 0)} " + L("秒", "s"), "#9aa3b5")]
        for label, colour in chips:
            if not label:
                continue
            item = cv.create_text(x + 12, y + 13, text=label, font=(CN, 9, "bold"), fill=colour, anchor="w")
            bx = cv.bbox(item)
            back = _rrect(cv, x, y, bx[2] + 12, y + 26, 12, fill="#171b28", outline="#2a3044")
            cv.tag_lower(back, item)
            x = bx[2] + 22
        y = text(x0, 74, r["request"], (CN, 17, "bold"), TEXT) + 22
        cv.create_line(x0, y, w - 40, y, fill=LINE)
        y += 22
        rail_x, tx = x0 + 8, x0 + 34
        rail_top = y + 8
        last = rail_top

        def node(cy, colour, radius):
            nonlocal last
            cv.create_oval(rail_x - radius, cy - radius, rail_x + radius, cy + radius, fill=colour, outline="",
                           tags="node")
            last = cy

        steps = r.get("steps", [])
        if steps:
            cv.create_text(tx, y, text=L(f"操作  ·  {len(steps)} 步", f"Actions  ·  {len(steps)}"), font=(CN, 9, "bold"), fill="#9aa3b5", anchor="nw")
            node(y + 8, "#5b6480", 3)
            y += 30
        for s in steps:
            cmd, _, outcome = s.partition(" -> ")
            bad = _is_bad(outcome)
            colour = C_BAD if bad else (C_WARN if "dry run" in outcome.lower() else C_STEP)
            top = y
            bottom = text(tx + 14, y + 10, cmd, (MONO, 10), "#d7deec", wrap - 60)
            if outcome:
                mark = "✕ " if bad else ("○ " if colour == C_WARN else "✓ ")
                bottom = text(tx + 14, bottom + 3, mark + outcome, (CN, 9), colour if colour != C_STEP else DIM,
                              wrap - 60)
            back = _rrect(cv, tx, top, w - 44, bottom + 10, 12, fill="#171b28",
                          outline="#5a2b33" if bad else "#222838")
            cv.tag_lower(back)
            node(top + 18, colour, 4)
            y = bottom + 20
        for s in r.get("said", []):
            y += 6
            top = y
            bottom = text(tx + 16, y + 12, s, (CN, 12), "#ffe9a8", wrap - 64)
            back = _rrect(cv, tx, top, w - 44, bottom + 12, 14, fill="#221f17", outline="#4a4126")
            cv.tag_lower(back)
            node(top + 20, C_SAY, 5)
            y = bottom + 22
        y += 6
        colour = C_OK if ok else C_BAD
        node(y + 10, colour, 6)
        bottom = text(tx, y, L("完成", "Done") if ok else L("未完成", "Not finished"), (CN, 12, "bold"), colour)
        if r.get("summary"):
            bottom = text(tx, bottom + 4, r["summary"], (CN, 10), "#9aa3b5")
        if last > rail_top:
            rail = cv.create_line(rail_x, rail_top, rail_x, last, fill="#2f3650", width=1)
            cv.tag_lower(rail, "node")
        cv.configure(scrollregion=(0, 0, w, max(bottom + 40, cv.winfo_height())))
        cv.yview_moveto(0)

    def _clear(self) -> None:
        from tkinter import messagebox
        if messagebox.askyesno(L("清空历史", "Clear history"), L("删除本机保存的全部历史记录？此操作无法撤销。", "Delete all history saved on this PC? This cannot be undone."), parent=self.win):
            clear()
            self.refresh()
