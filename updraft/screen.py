"""Screen capture and the mapping between screenshot pixels and screen pixels."""
from __future__ import annotations

import base64
import io
import math
import os
from dataclasses import dataclass

import mss
from PIL import Image

from .platform import system


def _grab(sct, box: dict) -> Image.Image:
    """The pixels of a screen rectangle. Where the system can, without Updraft's own windows, so they
    need not hide from the person's screenshots."""
    got = system.grab_pixels(box["left"], box["top"], box["width"], box["height"])
    if got is not None:
        w, h, data, row = got
        return Image.frombuffer("RGBA", (w, h), data, "raw", "BGRA", row, 1).convert("RGB")
    shot = sct.grab(box)
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    if os.environ.get("UPDRAFT_OVERLAY_CAPTURE"):       # our windows show in captures: cover them in this one
        _cover(img, box, system.own_window_boxes())
    return img


COVER = (96, 96, 96)


def _cover(img: Image.Image, box: dict, boxes) -> None:
    """Paint over the parts of `img` (a picture of the screen rectangle `box`) that show Updraft's own windows."""
    for left, top, right, bottom in boxes:
        part = (max(0, left - box["left"]), max(0, top - box["top"]),
                min(img.width, right - box["left"]), min(img.height, bottom - box["top"]))
        if part[2] > part[0] and part[3] > part[1]:
            img.paste(COVER, part)

# (max long edge, max visual tokens) by vision tier. A model resizes anything
# larger on its side, which would silently shift every coordinate, so the
# frame is sized to fit before it is sent.
TIERS = {"high": (2576, 4784), "standard": (1568, 1568)}


def resized_size(width: int, height: int, max_edge: int, max_tokens: int) -> tuple[int, int]:
    """Largest aspect-preserving size within both limits (28 px patches)."""
    def fits(w: int, h: int) -> bool:
        return (math.ceil(w / 28) * 28 <= max_edge and math.ceil(h / 28) * 28 <= max_edge
                and math.ceil(w / 28) * math.ceil(h / 28) <= max_tokens)
    if fits(width, height):
        return width, height
    if height > width:
        h, w = resized_size(height, width, max_edge, max_tokens)
        return w, h
    aspect = width / height
    lo, hi = 1, width
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if fits(mid, max(round(mid / aspect), 1)):
            lo = mid
        else:
            hi = mid
    return lo, max(round(lo / aspect), 1)


@dataclass
class Frame:
    image: Image.Image       # what the model sees
    left: int                # screen position of the captured monitor
    top: int
    width: int               # its size in screen pixels
    height: int

    @property
    def size(self) -> tuple[int, int]:
        return self.image.size

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        w, h = self.image.size
        x = min(max(x, 0), w - 1)
        y = min(max(y, 0), h - 1)
        return (self.left + int(round((x + 0.5) * self.width / w - 0.5)),
                self.top + int(round((y + 0.5) * self.height / h - 0.5)))

    def to_image(self, sx: float, sy: float) -> tuple[int, int]:
        w, h = self.image.size
        return (int(round((sx - self.left) * w / self.width)),
                int(round((sy - self.top) * h / self.height)))

    def contains_screen(self, sx: float, sy: float) -> bool:
        return self.left <= sx < self.left + self.width and self.top <= sy < self.top + self.height

    def jpeg_b64(self, quality: int = 75) -> str:
        buf = io.BytesIO()
        self.image.save(buf, "JPEG", quality=quality)
        return base64.standard_b64encode(buf.getvalue()).decode("ascii")


def capture(tier: str = "high", monitor: int = 1) -> Frame:
    max_edge, max_tokens = TIERS.get(tier, TIERS["standard"])
    with mss.MSS() as sct:
        mon = sct.monitors[monitor if monitor < len(sct.monitors) else 1]
        img = _grab(sct, mon)
    w, h = resized_size(img.width, img.height, max_edge, max_tokens)
    if (w, h) != img.size:
        img = img.resize((w, h), Image.HAMMING)     # half the time of LANCZOS, no visible difference at this ratio
    return Frame(img, mon["left"], mon["top"], mon["width"], mon["height"])


def capture_region(left: int, top: int, width: int, height: int, tier: str = "standard") -> Frame:
    """A part of the screen (screen pixels), enlarged or reduced to the tier's size: a zoomed look."""
    max_edge, max_tokens = TIERS.get(tier, TIERS["standard"])
    with mss.MSS() as sct:
        img = _grab(sct, {"left": int(left), "top": int(top), "width": int(width), "height": int(height)})
    scale = min(max_edge / img.width, max_edge / img.height, 3.0)
    w, h = resized_size(int(img.width * scale), int(img.height * scale), max_edge, max_tokens)
    if (w, h) != img.size:
        img = img.resize((w, h), Image.LANCZOS)
    return Frame(img, int(left), int(top), int(width), int(height))


def fake_frame(width: int = 1920, height: int = 1080, tier: str = "standard") -> Frame:
    """A blank frame for tests and the offline demo: nothing is captured."""
    w, h = resized_size(width, height, *TIERS[tier])
    return Frame(Image.new("RGB", (w, h), (30, 30, 36)), 0, 0, width, height)
