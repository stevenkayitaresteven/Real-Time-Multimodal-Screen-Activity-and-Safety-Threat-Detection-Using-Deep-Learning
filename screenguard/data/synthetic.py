"""Procedural generator of synthetic, fully-labelled screen captures.

Real screen-capture datasets with joint activity / threat / NSFW labels do not
exist publicly, and collecting them raises obvious privacy issues.  This
module renders realistic-looking desktop and mobile screens with PIL so the
whole pipeline (training, evaluation, real-time inference) can be developed
and tested offline.  Each sample comes with:

* ``image``     – the rendered RGB frame
* ``text``      – the visible text in approximate reading order (what a perfect
                  OCR engine would return; occluded text is removed)
* ``url``       – the URL in the address bar, if any
* ``activity``  – one of :data:`screenguard.taxonomy.ACTIVITY_CLASSES`
* ``threat``    – one of :data:`screenguard.taxonomy.THREAT_CLASSES`

The generator never produces NSFW content.  To train the NSFW head, external
images are composited into a screen's media slot via ``content_image``
(see :class:`screenguard.data.datasets.ImageFolderComposite`).
"""
from __future__ import annotations

import os
import random
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from ..analysis.brands import BRANDS
from ..taxonomy import ACTIVITY_CLASSES, MEDIA_ACTIVITIES, THREAT_COMPATIBILITY
from . import text_corpus as tc

Box = Tuple[int, int, int, int]
RGB = Tuple[int, int, int]

# --------------------------------------------------------------------------- #
# Fonts
# --------------------------------------------------------------------------- #
FONT_DIRS = ["/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts"),
             os.path.expanduser("~/.local/share/fonts"), "C:/Windows/Fonts", "/System/Library/Fonts",
             "/Library/Fonts"]
FONT_NAMES = {
    "sans": ["DejaVuSans.ttf", "LiberationSans-Regular.ttf", "FreeSans.ttf", "NotoSans-Regular.ttf",
             "Arial.ttf", "arial.ttf", "segoeui.ttf"],
    "bold": ["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "FreeSansBold.ttf", "NotoSans-Bold.ttf",
             "Arial Bold.ttf", "arialbd.ttf", "segoeuib.ttf"],
    "mono": ["DejaVuSansMono.ttf", "LiberationMono-Regular.ttf", "FreeMono.ttf", "JetBrainsMono-Regular.ttf",
             "consola.ttf", "Courier New.ttf"],
}


@lru_cache(maxsize=1)
def _font_index() -> Dict[str, str]:
    index: Dict[str, str] = {}
    wanted = {n for names in FONT_NAMES.values() for n in names}
    for root in FONT_DIRS:
        if not os.path.isdir(root):
            continue
        for dirpath, _, files in os.walk(root):
            for f in files:
                if f in wanted and f not in index:
                    index[f] = os.path.join(dirpath, f)
    return index


def available_fonts(kind: str) -> List[str]:
    idx = _font_index()
    return [idx[n] for n in FONT_NAMES[kind] if n in idx]


@lru_cache(maxsize=1024)
def _load_font(path: Optional[str], size: int) -> ImageFont.ImageFont:
    if path is None:
        try:
            return ImageFont.load_default(size=size)
        except TypeError:  # Pillow < 10.1
            return ImageFont.load_default()
    return ImageFont.truetype(path, size)


class FontBook:
    """Picks one font file per kind for a given screen (consistent typography)."""

    def __init__(self, rng: random.Random):
        self.paths: Dict[str, Optional[str]] = {}
        for kind in FONT_NAMES:
            options = available_fonts(kind)
            self.paths[kind] = rng.choice(options) if options else None

    def get(self, kind: str, size: int) -> ImageFont.ImageFont:
        return _load_font(self.paths.get(kind), max(6, int(size)))


# --------------------------------------------------------------------------- #
# Theme and drawing context
# --------------------------------------------------------------------------- #
ACCENTS: List[RGB] = [(26, 115, 232), (0, 120, 212), (16, 163, 127), (229, 9, 20), (124, 58, 237),
                      (234, 88, 12), (8, 145, 178), (219, 39, 119), (37, 99, 235), (22, 163, 74)]


@dataclass
class Theme:
    dark: bool
    bg: RGB
    fg: RGB
    muted: RGB
    panel: RGB
    border: RGB
    accent: RGB


def make_theme(rng: random.Random, dark: Optional[bool] = None, accent: Optional[RGB] = None) -> Theme:
    dark = rng.random() < 0.35 if dark is None else dark
    accent = accent or rng.choice(ACCENTS)
    j = lambda c, k=6: tuple(max(0, min(255, v + rng.randint(-k, k))) for v in c)  # noqa: E731
    if dark:
        return Theme(True, j((32, 33, 36)), j((232, 234, 237)), j((154, 160, 166)), j((48, 49, 52)), j((70, 72, 76)), accent)
    return Theme(False, j((255, 255, 255), 3), j((32, 33, 36)), j((95, 99, 104)), j((241, 243, 244)), j((218, 220, 224)), accent)


def _clip_box(b: Sequence[float]) -> Box:
    x0, y0, x1, y1 = (int(round(v)) for v in b)
    return (x0, y0, max(x0, x1), max(y0, y1))


class Ctx:
    """Drawing context that also records every string drawn (the OCR ground truth)."""

    def __init__(self, img: Image.Image, rng: random.Random, theme: Theme, fonts: FontBook, scale: float,
                 content_image: Optional[Image.Image] = None):
        self.img = img
        self.d = ImageDraw.Draw(img)
        self.rng = rng
        self.t = theme
        self.fonts = fonts
        self.scale = scale
        self.texts: List[Tuple[float, float, str]] = []
        self.content_image = content_image
        self.media_used = False
        self.compact = False

    # -- units ------------------------------------------------------------- #
    def px(self, v: float) -> int:
        return max(1, int(round(v * self.scale)))

    def font(self, size: float, kind: str = "sans") -> ImageFont.ImageFont:
        return self.fonts.get(kind, max(6, int(round(size * self.scale))))

    def line_h(self, size: float, gap: float = 1.4) -> int:
        return max(7, int(round(size * self.scale * gap)))

    # -- primitives -------------------------------------------------------- #
    def rect(self, b: Sequence[float], fill=None, outline=None, width: int = 1) -> None:
        self.d.rectangle(_clip_box(b), fill=fill, outline=outline, width=width)

    def rrect(self, b: Sequence[float], r: float, fill=None, outline=None, width: int = 1) -> None:
        bb = _clip_box(b)
        r = max(0, min(int(r), (bb[2] - bb[0]) // 2, (bb[3] - bb[1]) // 2))
        self.d.rounded_rectangle(bb, radius=r, fill=fill, outline=outline, width=width)

    def circle(self, cx: float, cy: float, r: float, fill=None, outline=None) -> None:
        self.d.ellipse(_clip_box((cx - r, cy - r, cx + r, cy + r)), fill=fill, outline=outline)

    def bars(self, x: float, y: float, w: float, n: int, color=None, h: Optional[float] = None,
             gap: Optional[float] = None) -> float:
        """Grey placeholder bars (unreadable 'skeleton' text)."""
        h = h or self.px(6)
        gap = gap or self.px(12)
        for i in range(n):
            ww = w * self.rng.uniform(0.55, 1.0)
            self.rrect((x, y, x + ww, y + h), h / 2, fill=color or self.t.border)
            y += gap
        return y

    def ellipsize(self, s: str, f: ImageFont.ImageFont, max_w: float) -> str:
        if max_w <= 0:
            return ""
        if self.d.textlength(s, font=f) <= max_w:
            return s
        lo, hi = 0, len(s)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.d.textlength(s[:mid] + "...", font=f) <= max_w:
                lo = mid
            else:
                hi = mid - 1
        return s[:lo] + "..." if lo > 0 else ""

    def text(self, x: float, y: float, s: str, size: float = 13, kind: str = "sans", fill=None,
             max_w: Optional[float] = None, record: bool = True, anchor: Optional[str] = None) -> float:
        f = self.font(size, kind)
        if max_w is not None:
            s = self.ellipsize(s, f, max_w)
        if not s:
            return 0.0
        self.d.text((x, y), s, font=f, fill=fill or self.t.fg, anchor=anchor)
        w = self.d.textlength(s, font=f)
        if record and s.strip():
            rx = x - w / 2 if anchor and anchor[0] == "m" else x
            self.texts.append((y, rx, s))
        return w

    def wrap(self, s: str, f: ImageFont.ImageFont, max_w: float) -> List[str]:
        lines: List[str] = []
        cur = ""
        for word in s.split():
            cand = f"{cur} {word}".strip()
            if self.d.textlength(cand, font=f) <= max_w or not cur:
                cur = cand
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        return lines

    def para(self, x: float, y: float, w: float, s: str, size: float = 13, kind: str = "sans", fill=None,
             gap: float = 1.45, max_y: Optional[float] = None) -> float:
        f = self.font(size, kind)
        lh = self.line_h(size, gap)
        for line in self.wrap(s, f, w):
            if max_y is not None and y + lh > max_y:
                break
            self.text(x, y, self.ellipsize(line, f, w), size, kind, fill)
            y += lh
        return y

    def occlude(self, b: Sequence[float]) -> None:
        """Forget recorded text hidden behind an overlay drawn over ``b``."""
        x0, y0, x1, y1 = b
        self.texts = [(y, x, s) for (y, x, s) in self.texts if not (x0 <= x <= x1 and y0 <= y <= y1)]

    def media(self, b: Sequence[float], radius: float = 0) -> None:
        """Draw the primary media slot (external content image if provided)."""
        bb = _clip_box(b)
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        if w < 4 or h < 4:
            return
        if self.content_image is not None and not self.media_used:
            self.media_used = True
            tile = cover_resize(self.content_image, w, h)
        else:
            tile = procedural_photo(self.rng, w, h)
        if radius > 0:
            mask = Image.new("L", (w, h), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=int(radius), fill=255)
            self.img.paste(tile, bb[:2], mask)
        else:
            self.img.paste(tile, bb[:2])

    def final_text(self) -> str:
        if not self.texts:
            return ""
        bucket = max(4, self.px(7))
        items = sorted(self.texts, key=lambda t: (int(t[0] // bucket), t[1]))
        lines: List[str] = []
        cur_key, cur = None, []
        for y, x, s in items:
            key = int(y // bucket)
            if cur_key is not None and key != cur_key:
                lines.append(" ".join(cur))
                cur = []
            cur_key = key
            cur.append(s)
        if cur:
            lines.append(" ".join(cur))
        return "\n".join(lines)


def cover_resize(img: Image.Image, w: int, h: int) -> Image.Image:
    img = img.convert("RGB")
    s = max(w / img.width, h / img.height)
    nw, nh = max(w, int(img.width * s + 0.5)), max(h, int(img.height * s + 0.5))
    img = img.resize((nw, nh), Image.BILINEAR)
    left, top = (nw - w) // 2, (nh - h) // 2
    return img.crop((left, top, left + w, top + h))


def procedural_photo(rng: random.Random, w: int, h: int) -> Image.Image:
    """Cheap 'photo-like' content: gradient sky, blobs and horizon, blurred."""
    sw, sh = max(8, w // 6), max(8, h // 6)
    small = Image.new("RGB", (sw, sh))
    d = ImageDraw.Draw(small)
    c0 = tuple(rng.randint(0, 255) for _ in range(3))
    c1 = tuple(rng.randint(0, 255) for _ in range(3))
    for yy in range(sh):
        a = yy / max(1, sh - 1)
        d.line([(0, yy), (sw, yy)], fill=tuple(int(c0[k] * (1 - a) + c1[k] * a) for k in range(3)))
    for _ in range(rng.randint(2, 7)):
        cx, cy, r = rng.uniform(0, sw), rng.uniform(0, sh), rng.uniform(sw * 0.05, sw * 0.4)
        col = tuple(rng.randint(0, 255) for _ in range(3))
        if rng.random() < 0.5:
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col)
        else:
            d.polygon([(cx - r, sh), (cx, cy), (cx + r * 1.5, sh)], fill=col)
    return small.resize((w, h), Image.BILINEAR).filter(ImageFilter.GaussianBlur(radius=0.8))


# --------------------------------------------------------------------------- #
# Reusable widgets
# --------------------------------------------------------------------------- #
def window(ctx: Ctx, b: Box, title: str, style: str, bar_color: Optional[RGB] = None) -> Box:
    x0, y0, x1, y1 = b
    th = ctx.px(30)
    ctx.rect(b, fill=ctx.t.bg, outline=ctx.t.border)
    ctx.rect((x0, y0, x1, y0 + th), fill=bar_color or ctx.t.panel)
    if style == "mac":
        for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
            ctx.circle(x0 + ctx.px(14 + 20 * i), y0 + th / 2, ctx.px(6), fill=c)
        ctx.text((x0 + x1) / 2, y0 + th / 2, title, 12, fill=ctx.t.muted, anchor="mm", max_w=(x1 - x0) * 0.5)
    else:
        ctx.rect((x0 + ctx.px(10), y0 + ctx.px(9), x0 + ctx.px(22), y0 + ctx.px(21)), fill=ctx.t.accent)
        ctx.text(x0 + ctx.px(30), y0 + ctx.px(8), title, 12, fill=ctx.t.fg, max_w=(x1 - x0) * 0.6)
        cx = x1 - ctx.px(20)
        for sym in ("x", "box", "min"):
            if sym == "x":
                ctx.d.line([(cx - ctx.px(5), y0 + th / 2 - ctx.px(5)), (cx + ctx.px(5), y0 + th / 2 + ctx.px(5))], fill=ctx.t.muted, width=1)
                ctx.d.line([(cx - ctx.px(5), y0 + th / 2 + ctx.px(5)), (cx + ctx.px(5), y0 + th / 2 - ctx.px(5))], fill=ctx.t.muted, width=1)
            elif sym == "box":
                ctx.rect((cx - ctx.px(5), y0 + th / 2 - ctx.px(5), cx + ctx.px(5), y0 + th / 2 + ctx.px(5)), outline=ctx.t.muted)
            else:
                ctx.d.line([(cx - ctx.px(5), y0 + th / 2), (cx + ctx.px(5), y0 + th / 2)], fill=ctx.t.muted, width=1)
            cx -= ctx.px(40)
    return (x0, y0 + th, x1, y1)


def browser(ctx: Ctx, b: Box, url: str, tabs: List[str]) -> Box:
    x0, y0, x1, y1 = b
    t = ctx.t
    y = y0
    if not ctx.compact:
        th = ctx.px(32)
        ctx.rect((x0, y, x1, y + th), fill=t.panel)
        tx = x0 + ctx.px(8)
        tw = min(ctx.px(220), (x1 - x0 - ctx.px(60)) / max(1, len(tabs)))
        for i, title in enumerate(tabs):
            fill = t.bg if i == 0 else t.panel
            ctx.rrect((tx, y + ctx.px(5), tx + tw - ctx.px(4), y + th), ctx.px(8), fill=fill)
            ctx.text(tx + ctx.px(10), y + ctx.px(11), title, 11, fill=t.fg if i == 0 else t.muted, max_w=tw - ctx.px(24))
            tx += tw
        y += th
    bh = ctx.px(40)
    ctx.rect((x0, y, x1, y + bh), fill=t.bg)
    ax = x0 + ctx.px(8)
    if not ctx.compact:
        for _ in range(3):
            ctx.circle(ax + ctx.px(10), y + bh / 2, ctx.px(7), outline=t.muted)
            ax += ctx.px(28)
    ar = (ax + ctx.px(6), y + ctx.px(7), x1 - ctx.px(10), y + bh - ctx.px(7))
    ctx.rrect(ar, ctx.px(15), fill=t.panel)
    lx = ar[0] + ctx.px(12)
    shown = url
    https = url.startswith("https://")
    if https:
        # padlock
        ctx.rect((lx, y + bh / 2 - ctx.px(2), lx + ctx.px(9), y + bh / 2 + ctx.px(6)), fill=t.muted)
        ctx.d.arc(_clip_box((lx + ctx.px(1), y + bh / 2 - ctx.px(8), lx + ctx.px(8), y + bh / 2 + ctx.px(2))), 180, 360, fill=t.muted, width=max(1, ctx.px(2)))
        lx += ctx.px(18)
        if ctx.rng.random() < 0.6:
            shown = url[len("https://"):]
    else:
        lx += ctx.text(lx, y + ctx.px(13), "Not secure", 11, fill=(217, 48, 37)) + ctx.px(8)
        if ctx.rng.random() < 0.5 and url.startswith("http://"):
            shown = url[len("http://"):]
    ctx.text(lx, y + ctx.px(13), shown, 12, fill=t.fg, max_w=ar[2] - lx - ctx.px(10))
    y += bh
    ctx.d.line([(x0, y), (x1, y)], fill=t.border)
    return (x0, y + 1, x1, y1)


def button(ctx: Ctx, x: float, y: float, label: str, color: RGB, size: float = 13, w: Optional[float] = None,
           fg: RGB = (255, 255, 255)) -> Box:
    f = ctx.font(size, "bold")
    tw = ctx.d.textlength(label, font=f)
    w = w or tw + ctx.px(32)
    h = ctx.line_h(size, 2.3)
    ctx.rrect((x, y, x + w, y + h), ctx.px(6), fill=color)
    ctx.text(x + w / 2, y + h / 2, label, size, "bold", fill=fg, anchor="mm")
    return (int(x), int(y), int(x + w), int(y + h))


def input_box(ctx: Ctx, x: float, y: float, w: float, placeholder: str, size: float = 12) -> float:
    h = ctx.line_h(size, 2.4)
    ctx.rrect((x, y, x + w, y + h), ctx.px(5), fill=ctx.t.bg, outline=ctx.t.border)
    ctx.text(x + ctx.px(10), y + (h - ctx.px(size)) / 2, placeholder, size, fill=ctx.t.muted, max_w=w - ctx.px(20))
    return y + h


def modal(ctx: Ctx, area: Box, w_frac: float, h_frac: float, title: str, lines: List[str], header: RGB,
          buttons: Sequence[Tuple[str, RGB]] = (), dim: bool = True, title_color: RGB = (255, 255, 255)) -> Box:
    x0, y0, x1, y1 = area
    if dim:
        overlay = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, ctx.rng.randint(70, 150)))
        ctx.img.paste(overlay, (x0, y0), overlay)
    w, h = (x1 - x0) * w_frac, (y1 - y0) * h_frac
    mx0, my0 = x0 + ((x1 - x0) - w) / 2, y0 + ((y1 - y0) - h) / 2
    mb = (mx0, my0, mx0 + w, my0 + h)
    ctx.occlude(mb)
    ctx.rrect(mb, ctx.px(8), fill=ctx.t.bg, outline=ctx.t.border)
    hh = ctx.line_h(15, 2.2)
    ctx.rrect((mx0, my0, mx0 + w, my0 + hh), ctx.px(8), fill=header)
    ctx.rect((mx0, my0 + hh / 2, mx0 + w, my0 + hh), fill=header)
    ctx.text(mx0 + ctx.px(14), my0 + (hh - ctx.px(15)) / 2, title, 15, "bold", fill=title_color, max_w=w - ctx.px(28))
    y = my0 + hh + ctx.px(12)
    bottom = my0 + h - (ctx.line_h(13, 2.3) + ctx.px(16) if buttons else ctx.px(10))
    for line in lines:
        y = ctx.para(mx0 + ctx.px(14), y, w - ctx.px(28), line, 13, max_y=bottom) + ctx.px(4)
    bx = mx0 + w - ctx.px(14)
    for label, color in reversed(list(buttons)):
        f = ctx.font(13, "bold")
        bw = ctx.d.textlength(label, font=f) + ctx.px(32)
        bx -= bw
        button(ctx, bx, my0 + h - ctx.line_h(13, 2.3) - ctx.px(10), label, color, w=bw)
        bx -= ctx.px(8)
    return _clip_box(mb)


def avatar(ctx: Ctx, cx: float, cy: float, r: float) -> None:
    ctx.circle(cx, cy, r, fill=tuple(ctx.rng.randint(60, 220) for _ in range(3)))


def qr_like(ctx: Ctx, x: float, y: float, size: float) -> None:
    n = 21
    cell = size / n
    ctx.rect((x, y, x + size, y + size), fill=(255, 255, 255))
    for i in range(n):
        for j in range(n):
            if ctx.rng.random() < 0.5 or (i < 7 and j < 7) or (i < 7 and j > 13) or (i > 13 and j < 7):
                ctx.rect((x + i * cell, y + j * cell, x + (i + 1) * cell, y + (j + 1) * cell), fill=(0, 0, 0))


def download_bar(ctx: Ctx, b: Box, filename: str, size: str, warn: bool) -> None:
    x0, y0, x1, y1 = b
    h = ctx.px(44)
    bar = (x0, y1 - h, x1, y1)
    ctx.occlude(bar)
    ctx.rect(bar, fill=ctx.t.panel, outline=ctx.t.border)
    ctx.rect((x0 + ctx.px(12), y1 - h + ctx.px(10), x0 + ctx.px(36), y1 - ctx.px(10)), fill=(217, 48, 37) if warn else ctx.t.accent)
    ctx.text(x0 + ctx.px(44), y1 - h + ctx.px(8), filename, 12, max_w=(x1 - x0) * 0.45)
    msg = "This type of file can harm your computer." if warn or filename.endswith(".exe") else f"{size} - Done"
    ctx.text(x0 + ctx.px(44), y1 - h + ctx.px(24), msg, 10, fill=ctx.t.muted, max_w=(x1 - x0) * 0.45)
    if warn or filename.endswith((".exe", ".msi")):
        button(ctx, x1 - ctx.px(190), y1 - h + ctx.px(8), "Keep", ctx.t.accent, 11)
        button(ctx, x1 - ctx.px(110), y1 - h + ctx.px(8), "Discard", (120, 120, 120), 11)


# --------------------------------------------------------------------------- #
# Web pages
# --------------------------------------------------------------------------- #
def site_header(ctx: Ctx, b: Box, site: str, color: Optional[RGB] = None) -> int:
    x0, y0, x1, _ = b
    h = ctx.px(48)
    color = color or (ctx.t.accent if ctx.rng.random() < 0.5 else ctx.t.bg)
    ctx.rect((x0, y0, x1, y0 + h), fill=color)
    fg = (255, 255, 255) if color != ctx.t.bg else ctx.t.fg
    ctx.text(x0 + ctx.px(20), y0 + ctx.px(14), site.split(".")[0].title(), 17, "bold", fill=fg)
    if not ctx.compact:
        x = x0 + (x1 - x0) * 0.42
        for item in ctx.rng.sample(["Home", "News", "Sport", "Tech", "About", "Blog", "Docs", "Pricing", "Login"], 5):
            x += ctx.text(x, y0 + ctx.px(17), item, 12, fill=fg) + ctx.px(22)
            if x > x1 - ctx.px(60):
                break
    return y0 + h


def page_article(ctx: Ctx, b: Box, site: str) -> None:
    x0, y0, x1, y1 = b
    y = site_header(ctx, b, site) + ctx.px(18)
    main_w = (x1 - x0) * (1.0 if ctx.compact else 0.64)
    mx = x0 + ctx.px(24)
    cw = main_w - ctx.px(48)
    y = ctx.para(mx, y, cw, tc.headline(ctx.rng), 24, "bold", gap=1.25)
    ctx.text(mx, y + ctx.px(4), f"By {tc.name(ctx.rng)} - {ctx.rng.randint(1, 28)} Nov 2026", 11, fill=ctx.t.muted)
    y += ctx.px(26)
    if ctx.rng.random() < 0.75:
        mh = min(cw * 0.45, (y1 - y) * 0.45)
        ctx.media((mx, y, mx + cw, y + mh), radius=ctx.px(6))
        y += mh + ctx.px(14)
    while y < y1 - ctx.px(30):
        y = ctx.para(mx, y, cw, tc.paragraph(ctx.rng), 13, max_y=y1 - ctx.px(10)) + ctx.px(10)
    if not ctx.compact:
        sx = x0 + main_w
        sy = b[1] + ctx.px(70)
        ctx.text(sx, sy, "Most read", 14, "bold")
        sy += ctx.px(28)
        while sy < y1 - ctx.px(50):
            sy = ctx.para(sx, sy, (x1 - sx) - ctx.px(24), tc.headline(ctx.rng), 12, fill=ctx.t.accent, max_y=y1) + ctx.px(12)


def page_search(ctx: Ctx, b: Box, query: str) -> None:
    x0, y0, x1, y1 = b
    mx = x0 + ctx.px(24)
    ctx.text(mx, y0 + ctx.px(18), "Search", 20, "bold", fill=ctx.t.accent)
    input_box(ctx, mx + ctx.px(100), y0 + ctx.px(12), min(ctx.px(560), (x1 - x0) * 0.7), query)
    y = y0 + ctx.px(70)
    cw = min((x1 - x0) - ctx.px(48), ctx.px(640))
    while y < y1 - ctx.px(60):
        ctx.text(mx, y, tc.benign_url(ctx.rng), 11, fill=(24, 128, 56), max_w=cw)
        ctx.text(mx, y + ctx.px(16), tc.headline(ctx.rng), 15, fill=ctx.t.accent, max_w=cw)
        y = ctx.para(mx, y + ctx.px(38), cw, tc.sentence(ctx.rng), 12, fill=ctx.t.muted, max_y=y1) + ctx.px(18)


def page_shop(ctx: Ctx, b: Box, site: str) -> None:
    x0, y0, x1, y1 = b
    y = site_header(ctx, b, site) + ctx.px(16)
    cols = 2 if ctx.compact else 4
    gw = ((x1 - x0) - ctx.px(24) * (cols + 1)) / cols
    while y < y1 - ctx.px(80):
        for c in range(cols):
            gx = x0 + ctx.px(24) + c * (gw + ctx.px(24))
            ctx.media((gx, y, gx + gw, y + gw * 0.7), radius=ctx.px(6))
            ctx.text(gx, y + gw * 0.7 + ctx.px(6), f"{tc.pick(ctx.rng, tc.ADJ).title()} {tc.pick(ctx.rng, tc.GENERIC_WORDS)}", 12, max_w=gw)
            ctx.text(gx, y + gw * 0.7 + ctx.px(22), tc.money(ctx.rng), 13, "bold")
        y += gw * 0.7 + ctx.px(52)


def page_login(ctx: Ctx, b: Box, brand: str, lines: List[str], warn: bool) -> None:
    x0, y0, x1, y1 = b
    color = BRANDS[brand][1]
    ctx.rect(b, fill=ctx.t.panel if ctx.rng.random() < 0.5 else ctx.t.bg)
    cw = min(ctx.px(400), (x1 - x0) * 0.9)
    cx0 = x0 + ((x1 - x0) - cw) / 2
    cy0 = y0 + ctx.px(30)
    ctx.rrect((cx0, cy0, cx0 + cw, min(y1 - ctx.px(10), cy0 + ctx.px(420))), ctx.px(10), fill=ctx.t.bg, outline=ctx.t.border)
    y = cy0 + ctx.px(22)
    ctx.text(cx0 + cw / 2, y + ctx.px(12), brand, 24, "bold", fill=color, anchor="mm")
    y += ctx.px(44)
    ctx.text(cx0 + ctx.px(24), y, lines[0], 16, "bold", max_w=cw - ctx.px(48))
    y += ctx.px(30)
    msg = lines[1]
    if warn:
        hh = ctx.line_h(12) * len(ctx.wrap(msg, ctx.font(12), cw - ctx.px(68))) + ctx.px(12)
        ctx.rrect((cx0 + ctx.px(20), y - ctx.px(4), cx0 + cw - ctx.px(20), y + hh), ctx.px(5), fill=(252, 232, 230))
        y = ctx.para(cx0 + ctx.px(32), y + ctx.px(2), cw - ctx.px(68), msg, 12, fill=(165, 14, 14)) + ctx.px(14)
    else:
        y = ctx.para(cx0 + ctx.px(24), y, cw - ctx.px(48), msg, 12, fill=ctx.t.muted) + ctx.px(10)
    # lines: [title, message, email-field, password-field, button, *extra-fields]
    for field_label in [lines[2], lines[3]] + lines[5:]:
        y = input_box(ctx, cx0 + ctx.px(24), y, cw - ctx.px(48), field_label) + ctx.px(10)
    button(ctx, cx0 + ctx.px(24), y + ctx.px(4), lines[4], color, w=cw - ctx.px(48))


def page_full_warning(ctx: Ctx, b: Box, scam: Dict) -> None:
    x0, y0, x1, y1 = b
    bg = ctx.rng.choice([(200, 20, 20), (0, 90, 200), (20, 20, 20)])
    ctx.rect(b, fill=bg)
    cx = (x0 + x1) / 2
    y = y0 + (y1 - y0) * 0.12
    s = ctx.px(40)
    ctx.d.polygon([(cx, y), (cx - s, y + s * 1.6), (cx + s, y + s * 1.6)], fill=(255, 204, 0))
    ctx.text(cx, y + s * 1.05, "!", 30, "bold", fill=(0, 0, 0), anchor="mm", record=False)
    y += s * 1.6 + ctx.px(20)
    ctx.text(cx, y, scam["title"], 26, "bold", fill=(255, 255, 255), anchor="mt", max_w=(x1 - x0) * 0.9)
    y += ctx.px(46)
    for line in scam["lines"]:
        f = ctx.font(15, "bold")
        for wl in ctx.wrap(line, f, (x1 - x0) * 0.8):
            if y > y1 - ctx.px(20):
                break
            ctx.text(cx, y, wl, 15, "bold", fill=(255, 255, 255), anchor="mt")
            y += ctx.line_h(15)
        y += ctx.px(6)


def page_giveaway(ctx: Ctx, b: Box, scam: Dict) -> None:
    x0, y0, x1, y1 = b
    c0 = ctx.rng.choice([(255, 196, 0), (124, 58, 237), (16, 185, 129), (236, 72, 153)])
    ctx.rect(b, fill=ctx.t.bg)
    ctx.rect((x0, y0, x1, y0 + (y1 - y0) * 0.35), fill=c0)
    cx = (x0 + x1) / 2
    ctx.text(cx, y0 + ctx.px(28), scam["title"], 26, "bold", fill=(255, 255, 255), anchor="mt", max_w=(x1 - x0) * 0.9)
    y = y0 + (y1 - y0) * 0.35 + ctx.px(18)
    for line in scam["lines"]:
        y = ctx.para(x0 + (x1 - x0) * 0.12, y, (x1 - x0) * 0.76, line, 15, "bold", max_y=y1) + ctx.px(8)
    if y < y1 - ctx.px(130) and not ctx.compact:
        qr_like(ctx, cx - ctx.px(55), y + ctx.px(6), ctx.px(110))
    elif y < y1 - ctx.px(50):
        button(ctx, cx - ctx.px(90), y + ctx.px(6), "CLAIM NOW", (220, 38, 38), 15, w=ctx.px(180))


def page_video(ctx: Ctx, b: Box, site: str, title: str, scam: bool) -> None:
    x0, y0, x1, y1 = b
    ctx.rect(b, fill=ctx.t.bg)
    pw = (x1 - x0) * (1.0 if ctx.compact else 0.68)
    pad = 0 if ctx.compact else ctx.px(20)
    px0, py0 = x0 + pad, y0 + pad
    ph = min((pw - 2 * pad) * 9 / 16, (y1 - y0) * 0.7)
    player = (px0, py0, px0 + pw - 2 * pad, py0 + ph)
    video_player(ctx, player, scam)
    y = py0 + ph + ctx.px(12)
    y = ctx.para(px0 + ctx.px(4), y, pw - 2 * pad - ctx.px(8), title, 16, "bold", max_y=y1) + ctx.px(4)
    avatar(ctx, px0 + ctx.px(18), y + ctx.px(16), ctx.px(14))
    ctx.text(px0 + ctx.px(40), y + ctx.px(4), f"{tc.pick(ctx.rng, tc.BENIGN_WORDS).title()} {tc.pick(ctx.rng, ['TV', 'Lab', 'Studio', 'Official'])}", 13, "bold")
    ctx.text(px0 + ctx.px(40), y + ctx.px(20), f"{ctx.rng.randint(1, 900)}K views - {ctx.rng.randint(1, 11)} months ago", 11, fill=ctx.t.muted)
    if not ctx.compact:
        sx = x0 + pw
        sy = y0 + ctx.px(20)
        tw = (x1 - sx) - ctx.px(20)
        while sy < y1 - ctx.px(70):
            th = tw * 0.45 * 9 / 16
            ctx.media((sx, sy, sx + tw * 0.45, sy + th), radius=ctx.px(5))
            ctx.para(sx + tw * 0.48, sy, tw * 0.52, tc.video_title_benign(ctx.rng), 11, max_y=sy + th)
            sy += th + ctx.px(10)


def video_player(ctx: Ctx, b: Sequence[float], scam: bool) -> None:
    x0, y0, x1, y1 = (int(v) for v in b)
    ctx.rect((x0, y0, x1, y1), fill=(0, 0, 0))
    inset = ctx.px(4) if ctx.rng.random() < 0.3 else 0
    ctx.media((x0 + inset, y0 + inset, x1 - inset, y1 - inset))
    if scam:
        w = x1 - x0
        ctx.rect((x0, y0 + (y1 - y0) * 0.05, x1, y0 + (y1 - y0) * 0.25), fill=(0, 0, 0))
        coin = ctx.rng.choice(["BTC", "ETH"])
        ctx.text((x0 + x1) / 2, y0 + (y1 - y0) * 0.08, f"SEND 1 {coin} - GET 2 {coin} BACK", 20, "bold", fill=(255, 204, 0), anchor="mt", max_w=w * 0.9)
        ctx.text((x0 + x1) / 2, y0 + (y1 - y0) * 0.17, "OFFICIAL GIVEAWAY - LIVE NOW", 13, "bold", fill=(255, 255, 255), anchor="mt")
        qs = (y1 - y0) * 0.35
        qr_like(ctx, x1 - qs - ctx.px(14), y1 - qs - ctx.px(40), qs)
    # controls
    ch = ctx.px(34)
    overlay = Image.new("RGBA", (max(1, x1 - x0), ch), (0, 0, 0, 120))
    ctx.img.paste(overlay, (x0, y1 - ch), overlay)
    prog = ctx.rng.uniform(0.05, 0.95)
    ctx.rect((x0 + ctx.px(10), y1 - ch, x0 + ctx.px(10) + (x1 - x0 - ctx.px(20)) * prog, y1 - ch + ctx.px(3)), fill=(255, 0, 0) if ctx.rng.random() < 0.6 else ctx.t.accent)
    ctx.d.polygon([(x0 + ctx.px(14), y1 - ctx.px(24)), (x0 + ctx.px(14), y1 - ctx.px(8)), (x0 + ctx.px(28), y1 - ctx.px(16))], fill=(255, 255, 255))
    total = ctx.rng.randint(60, 7200)
    cur = int(total * prog)
    ctx.text(x0 + ctx.px(40), y1 - ctx.px(23), f"{cur // 60}:{cur % 60:02d} / {total // 60}:{total % 60:02d}", 11, fill=(255, 255, 255))
    if scam or ctx.rng.random() < 0.15:
        ctx.rrect((x0 + ctx.px(10), y0 + ctx.px(10), x0 + ctx.px(56), y0 + ctx.px(28)), ctx.px(3), fill=(220, 0, 0))
        ctx.text(x0 + ctx.px(33), y0 + ctx.px(19), "LIVE", 10, "bold", fill=(255, 255, 255), anchor="mm")


def page_social(ctx: Ctx, b: Box, posts: List[str], dm: Optional[str] = None) -> None:
    x0, y0, x1, y1 = b
    ctx.rect(b, fill=ctx.t.panel)
    if not ctx.compact:
        lx = x0 + ctx.px(20)
        ly = y0 + ctx.px(20)
        for item in ["Home", "Explore", "Notifications", "Messages", "Bookmarks", "Profile"]:
            ctx.circle(lx + ctx.px(8), ly + ctx.px(8), ctx.px(7), fill=ctx.t.muted)
            ctx.text(lx + ctx.px(26), ly, item, 14, "bold" if item == "Home" else "sans")
            ly += ctx.px(38)
        fx0, fx1 = x0 + (x1 - x0) * 0.24, x0 + (x1 - x0) * 0.70
    else:
        fx0, fx1 = x0 + ctx.px(8), x1 - ctx.px(8)
    y = y0 + ctx.px(12)
    for i, post in enumerate(posts):
        if y > y1 - ctx.px(80):
            break
        has_img = ctx.rng.random() < 0.6
        lines = ctx.wrap(post, ctx.font(13), (fx1 - fx0) - ctx.px(80))
        ph = ctx.px(52) + len(lines) * ctx.line_h(13) + ((fx1 - fx0) * 0.45 if has_img else 0) + ctx.px(36)
        ctx.rrect((fx0, y, fx1, min(y1, y + ph)), ctx.px(10), fill=ctx.t.bg, outline=ctx.t.border)
        avatar(ctx, fx0 + ctx.px(28), y + ctx.px(28), ctx.px(18))
        nm = tc.name(ctx.rng)
        ctx.text(fx0 + ctx.px(56), y + ctx.px(14), nm, 13, "bold")
        ctx.text(fx0 + ctx.px(56), y + ctx.px(31), f"@{nm.split()[0].lower()}{ctx.rng.randint(1, 999)} - {ctx.rng.randint(1, 59)}m", 11, fill=ctx.t.muted)
        yy = ctx.para(fx0 + ctx.px(56), y + ctx.px(52), (fx1 - fx0) - ctx.px(80), post, 13, max_y=y1)
        if has_img and yy < y1 - ctx.px(40):
            ih = min((fx1 - fx0) * 0.45, y1 - yy - ctx.px(30))
            ctx.media((fx0 + ctx.px(56), yy + ctx.px(6), fx1 - ctx.px(24), yy + ctx.px(6) + ih), radius=ctx.px(8))
            yy += ih + ctx.px(10)
        ctx.text(fx0 + ctx.px(56), yy + ctx.px(8), f"♡ {ctx.rng.randint(0, 9999)}   ↻ {ctx.rng.randint(0, 999)}   💬 {ctx.rng.randint(0, 500)}", 11, fill=ctx.t.muted, record=False)
        y += ph + ctx.px(12)
    if not ctx.compact:
        rx = x0 + (x1 - x0) * 0.72
        ry = y0 + ctx.px(20)
        if dm:
            ctx.rrect((rx, ry, x1 - ctx.px(16), y1 - ctx.px(16)), ctx.px(10), fill=ctx.t.bg, outline=ctx.t.border)
            ctx.text(rx + ctx.px(14), ry + ctx.px(12), "Messages", 15, "bold")
            ctx.rrect((rx + ctx.px(12), ry + ctx.px(44), x1 - ctx.px(30), ry + ctx.px(44) + (y1 - ry) * 0.45), ctx.px(10), fill=ctx.t.panel)
            ctx.para(rx + ctx.px(22), ry + ctx.px(54), (x1 - rx) - ctx.px(64), dm, 12, max_y=ry + (y1 - ry) * 0.5)
        else:
            ctx.text(rx, ry, "Trending", 15, "bold")
            ry += ctx.px(30)
            while ry < y1 - ctx.px(40):
                ctx.text(rx, ry, f"#{tc.pick(ctx.rng, tc.TOPICS).replace(' ', '')}", 12, "bold", max_w=(x1 - rx) - ctx.px(20))
                ctx.text(rx, ry + ctx.px(16), f"{ctx.rng.randint(1, 99)}K posts", 10, fill=ctx.t.muted)
                ry += ctx.px(40)
    elif dm:
        modal(ctx, b, 0.9, 0.42, "New message", [dm], ctx.t.accent, (("Open", ctx.t.accent),), dim=False)


# --------------------------------------------------------------------------- #
# Desktop / mobile applications
# --------------------------------------------------------------------------- #
def app_chat(ctx: Ctx, b: Box, msgs: List[Tuple[bool, str]], contact: str, attachment: Optional[str] = None) -> None:
    x0, y0, x1, y1 = b
    t = ctx.t
    green = ctx.rng.random() < 0.5
    mine_col = (217, 253, 211) if green and not t.dark else (0, 92, 75) if green else t.accent
    other_col = t.panel
    if not ctx.compact:
        sw = (x1 - x0) * 0.3
        ctx.rect((x0, y0, x0 + sw, y1), fill=t.bg)
        input_box(ctx, x0 + ctx.px(10), y0 + ctx.px(10), sw - ctx.px(20), "Search or start a new chat", 11)
        cy = y0 + ctx.px(56)
        while cy < y1 - ctx.px(50):
            avatar(ctx, x0 + ctx.px(30), cy + ctx.px(20), ctx.px(18))
            ctx.text(x0 + ctx.px(58), cy + ctx.px(6), tc.name(ctx.rng), 13, "bold", max_w=sw - ctx.px(110))
            ctx.text(x0 + sw - ctx.px(50), cy + ctx.px(8), f"{ctx.rng.randint(1, 12)}:{ctx.rng.randint(10, 59)}", 10, fill=t.muted)
            ctx.text(x0 + ctx.px(58), cy + ctx.px(24), tc.chat_benign(ctx.rng), 11, fill=t.muted, max_w=sw - ctx.px(70))
            cy += ctx.px(58)
        ctx.d.line([(x0 + sw, y0), (x0 + sw, y1)], fill=t.border)
        cx0 = x0 + sw
    else:
        cx0 = x0
    hh = ctx.px(52)
    ctx.rect((cx0, y0, x1, y0 + hh), fill=t.panel)
    avatar(ctx, cx0 + ctx.px(28), y0 + hh / 2, ctx.px(17))
    ctx.text(cx0 + ctx.px(54), y0 + ctx.px(10), contact, 14, "bold", max_w=(x1 - cx0) * 0.6)
    ctx.text(cx0 + ctx.px(54), y0 + ctx.px(29), ctx.rng.choice(["online", "last seen today", "typing...", "+1 555 0142"]), 11, fill=t.muted)
    bg = (236, 229, 221) if (green and not t.dark) else t.bg
    ctx.rect((cx0, y0 + hh, x1, y1 - ctx.px(52)), fill=bg)
    ih = ctx.px(52)
    ctx.rect((cx0, y1 - ih, x1, y1), fill=t.panel)
    input_box(ctx, cx0 + ctx.px(14), y1 - ih + ctx.px(9), (x1 - cx0) - ctx.px(80), "Type a message", 12)
    ctx.circle(x1 - ctx.px(30), y1 - ih / 2, ctx.px(15), fill=t.accent)
    # bubbles from the bottom up
    maxw = (x1 - cx0) * (0.75 if ctx.compact else 0.6)
    y = y1 - ih - ctx.px(12)
    f = ctx.font(13)
    for mine, msg in reversed(msgs):
        lines = ctx.wrap(msg, f, maxw - ctx.px(24))
        bh = len(lines) * ctx.line_h(13) + ctx.px(22)
        img_h = 0
        if attachment and msg == msgs[-1][1]:
            img_h = ctx.px(34)
        if y - bh - img_h < y0 + hh + ctx.px(8):
            break
        bw = max(ctx.d.textlength(l, font=f) for l in lines) + ctx.px(24) if lines else ctx.px(60)
        bw = max(bw, ctx.px(70))
        bx0 = x1 - ctx.px(16) - bw if mine else cx0 + ctx.px(16)
        top = y - bh - img_h
        ctx.rrect((bx0, top, bx0 + bw, y), ctx.px(9), fill=mine_col if mine else other_col)
        fg = (255, 255, 255) if (mine and (t.dark or not green)) else t.fg
        ty = top + ctx.px(8)
        if img_h:
            ctx.rrect((bx0 + ctx.px(6), ty, bx0 + bw - ctx.px(6), ty + img_h - ctx.px(6)), ctx.px(5), fill=t.border)
            ctx.text(bx0 + ctx.px(14), ty + ctx.px(8), "📎 " + attachment, 11, fill=t.fg, max_w=bw - ctx.px(30))
            ty += img_h
        for line in lines:
            ctx.text(bx0 + ctx.px(12), ty, line, 13, fill=fg)
            ty += ctx.line_h(13)
        y = top - ctx.px(10)
    if ctx.content_image is not None and y > y0 + hh + ctx.px(80):
        ih2 = min(y - (y0 + hh) - ctx.px(20), (x1 - cx0) * 0.35)
        bx0 = cx0 + ctx.px(16)
        ctx.media((bx0, y - ih2, bx0 + ih2 * 1.3, y), radius=ctx.px(8))


def app_email(ctx: Ctx, b: Box, email: Dict, url_button: bool) -> None:
    x0, y0, x1, y1 = b
    t = ctx.t
    if not ctx.compact:
        fw = (x1 - x0) * 0.16
        ctx.rect((x0, y0, x0 + fw, y1), fill=t.panel)
        button(ctx, x0 + ctx.px(12), y0 + ctx.px(12), "New mail", t.accent, 12)
        fy = y0 + ctx.px(60)
        for item in ["Inbox", "Starred", "Sent", "Drafts", "Spam", "Trash"]:
            ctx.text(x0 + ctx.px(20), fy, item, 12, "bold" if item == "Inbox" else "sans")
            fy += ctx.px(28)
        lw = (x1 - x0) * 0.3
        lx0 = x0 + fw
        ctx.rect((lx0, y0, lx0 + lw, y1), fill=t.bg)
        ly = y0 + ctx.px(8)
        for i in range(14):
            if ly > y1 - ctx.px(60):
                break
            if i == 1:
                ctx.rect((lx0, ly - ctx.px(4), lx0 + lw, ly + ctx.px(52)), fill=t.panel)
                sender, subject = email["sender"].split("<")[0].strip(), email["subject"]
            else:
                e = tc.email_benign(ctx.rng)
                sender, subject = e["sender"].split("<")[0].strip(), e["subject"]
            ctx.text(lx0 + ctx.px(14), ly, sender, 12, "bold", max_w=lw - ctx.px(70))
            ctx.text(lx0 + lw - ctx.px(48), ly, f"{ctx.rng.randint(1, 12)}:{ctx.rng.randint(10, 59)}", 10, fill=t.muted)
            ctx.text(lx0 + ctx.px(14), ly + ctx.px(18), subject, 11, max_w=lw - ctx.px(28))
            ctx.text(lx0 + ctx.px(14), ly + ctx.px(34), tc.sentence(ctx.rng), 10, fill=t.muted, max_w=lw - ctx.px(28))
            ly += ctx.px(60)
        ctx.d.line([(lx0 + lw, y0), (lx0 + lw, y1)], fill=t.border)
        rx0 = lx0 + lw
    else:
        rx0 = x0
    rx = rx0 + ctx.px(24)
    rw = (x1 - rx0) - ctx.px(48)
    y = y0 + ctx.px(18)
    y = ctx.para(rx, y, rw, email["subject"], 19, "bold", gap=1.3, max_y=y1) + ctx.px(8)
    avatar(ctx, rx + ctx.px(16), y + ctx.px(16), ctx.px(16))
    ctx.text(rx + ctx.px(42), y + ctx.px(2), email["sender"], 12, "bold", max_w=rw - ctx.px(42))
    ctx.text(rx + ctx.px(42), y + ctx.px(19), "to me", 11, fill=t.muted)
    y += ctx.px(50)
    for line in email["body"]:
        if line.startswith("http"):
            if url_button:
                bb = button(ctx, rx, y, ctx.rng.choice(["Verify Now", "Confirm Account", "Review Activity", "Update Payment"]), ctx.rng.choice([(0, 112, 186), (217, 48, 37), t.accent]), 13)
                y = bb[3] + ctx.px(8)
                if ctx.rng.random() < 0.5:  # link target visible on hover / in footer
                    ctx.text(rx, y, line, 10, fill=t.muted, max_w=rw)
                    y += ctx.px(18)
                continue
            ctx.text(rx, y, line, 12, fill=t.accent, max_w=rw)
            y += ctx.px(22)
            continue
        y = ctx.para(rx, y, rw, line, 13, max_y=y1 - ctx.px(10)) + ctx.px(8)
        if y > y1 - ctx.px(40):
            break
    if email.get("attachment") and y < y1 - ctx.px(50):
        ctx.rrect((rx, y + ctx.px(6), rx + min(rw, ctx.px(260)), y + ctx.px(46)), ctx.px(6), fill=t.panel, outline=t.border)
        ctx.rect((rx + ctx.px(10), y + ctx.px(14), rx + ctx.px(30), y + ctx.px(38)), fill=(217, 48, 37))
        ctx.text(rx + ctx.px(38), y + ctx.px(12), email["attachment"], 12, max_w=min(rw, ctx.px(260)) - ctx.px(46))
        ctx.text(rx + ctx.px(38), y + ctx.px(28), tc.file_size(ctx.rng), 10, fill=t.muted)


def app_document(ctx: Ctx, b: Box) -> None:
    x0, y0, x1, y1 = b
    t = ctx.t
    rh = ctx.px(28)
    ribbon = ctx.rng.choice([(43, 87, 154), (24, 90, 189), t.panel])
    ribbon_fg = t.fg if ribbon == t.panel else (255, 255, 255)
    ctx.rect((x0, y0, x1, y0 + rh), fill=ribbon)
    mx = x0 + ctx.px(14)
    for item in ["File", "Home", "Insert", "Layout", "References", "Review", "View", "Help"]:
        mx += ctx.text(mx, y0 + ctx.px(7), item, 11, fill=ribbon_fg) + ctx.px(18)
        if mx > x1 - ctx.px(40):
            break
    th = ctx.px(46)
    ctx.rect((x0, y0 + rh, x1, y0 + rh + th), fill=t.panel)
    bx = x0 + ctx.px(12)
    ctx.text(bx, y0 + rh + ctx.px(15), ctx.rng.choice(["Calibri", "Times New Roman", "Arial", "Georgia"]), 11)
    bx += ctx.px(130)
    ctx.text(bx, y0 + rh + ctx.px(15), str(ctx.rng.choice([11, 12, 14])), 11)
    bx += ctx.px(40)
    for _ in range(12):
        ctx.rrect((bx, y0 + rh + ctx.px(13), bx + ctx.px(18), y0 + rh + ctx.px(31)), ctx.px(3), fill=t.border)
        bx += ctx.px(28)
        if bx > x1 - ctx.px(40):
            break
    top = y0 + rh + th
    ctx.rect((x0, top, x1, y1), fill=(220, 221, 225) if not t.dark else (40, 40, 44))
    pw = min((x1 - x0) * 0.62, (y1 - top) * 1.1) if not ctx.compact else (x1 - x0) * 0.94
    px0 = x0 + ((x1 - x0) - pw) / 2
    ctx.rect((px0, top + ctx.px(16), px0 + pw, y1 + ctx.px(50)), fill=(255, 255, 255))
    pad = pw * 0.1
    y = top + ctx.px(16) + pad * 0.6
    doc = tc.word_doc(ctx.rng)
    y = ctx.para(px0 + pad, y, pw - 2 * pad, doc[0], 18, "bold", fill=(20, 20, 20)) + ctx.px(8)
    for p in doc[1:]:
        if y > y1 - ctx.px(20):
            break
        y = ctx.para(px0 + pad, y, pw - 2 * pad, p, 11, fill=(30, 30, 30), max_y=y1 - ctx.px(5)) + ctx.px(8)
    sb = ctx.px(22)
    ctx.rect((x0, y1 - sb, x1, y1), fill=t.panel)
    ctx.text(x0 + ctx.px(12), y1 - sb + ctx.px(5), f"Page 1 of {ctx.rng.randint(1, 40)}   {ctx.rng.randint(100, 9000)} words   English (US)", 10, fill=t.muted)


KEYWORDS = set("def class import from return for in if else elif while const let var function int include "
               "SELECT FROM WHERE GROUP BY ORDER DESC AS Sub End Shell try except with as void printf "
               "new await async export default public private static".split())
TOKEN_RE = re.compile(r"(\s+|'[^']*'|\"[^\"]*\"|#.*$|//.*$|\w+|[^\w\s])")


def code_line(ctx: Ctx, x: float, y: float, line: str, size: float, max_x: float) -> None:
    colors = {"kw": (197, 134, 192), "str": (206, 145, 120), "com": (106, 153, 85), "num": (181, 206, 168),
              "fn": (220, 220, 170), "def": (212, 212, 212)}
    if not ctx.t.dark:
        colors = {"kw": (0, 0, 255), "str": (163, 21, 21), "com": (0, 128, 0), "num": (9, 134, 88),
                  "fn": (121, 94, 38), "def": (30, 30, 30)}
    f = ctx.font(size, "mono")
    cx = x
    prev = ""
    for tok in TOKEN_RE.findall(line):
        if tok.isspace():
            cx += ctx.d.textlength(tok, font=f)
            continue
        if tok.startswith(("#", "//")):
            kind = "com"
        elif tok[:1] in "'\"":
            kind = "str"
        elif tok in KEYWORDS:
            kind = "kw"
        elif tok.isdigit():
            kind = "num"
        elif prev in ("def", "function", "class"):
            kind = "fn"
        else:
            kind = "def"
        w = ctx.d.textlength(tok, font=f)
        if cx + w > max_x:
            break
        ctx.d.text((cx, y), tok, font=f, fill=colors[kind])
        cx += w
        prev = tok
    if line.strip():
        ctx.texts.append((y, x, line))


def app_code(ctx: Ctx, b: Box, lines: List[str], filename: str) -> None:
    x0, y0, x1, y1 = b
    t = ctx.t
    ab = ctx.px(44)
    ctx.rect((x0, y0, x0 + ab, y1), fill=(51, 51, 51) if t.dark else (44, 44, 44))
    for i in range(5):
        ctx.rrect((x0 + ctx.px(12), y0 + ctx.px(14 + 44 * i), x0 + ab - ctx.px(12), y0 + ctx.px(34 + 44 * i)), ctx.px(3), fill=(130, 130, 130))
    ew = (x1 - x0) * 0.18
    ctx.rect((x0 + ab, y0, x0 + ab + ew, y1), fill=(37, 37, 38) if t.dark else (243, 243, 243))
    ctx.text(x0 + ab + ctx.px(12), y0 + ctx.px(10), "EXPLORER", 10, "bold", fill=t.muted)
    ey = y0 + ctx.px(34)
    files = [filename] + ctx.rng.sample(["main.py", "utils.py", "model.py", "train.py", "README.md", "config.yaml",
                                         "index.js", "package.json", "Dockerfile", "data.sql", ".gitignore"], 6)
    for fn in files:
        ctx.text(x0 + ab + ctx.px(22), ey, fn, 11, fill=t.fg, max_w=ew - ctx.px(30))
        ey += ctx.px(22)
    ex0 = x0 + ab + ew
    tb = ctx.px(32)
    ctx.rect((ex0, y0, x1, y0 + tb), fill=(45, 45, 45) if t.dark else (236, 236, 236))
    ctx.rect((ex0, y0, ex0 + ctx.px(150), y0 + tb), fill=(30, 30, 30) if t.dark else (255, 255, 255))
    ctx.text(ex0 + ctx.px(14), y0 + ctx.px(9), filename, 11)
    ctx.rect((ex0, y0 + tb, x1, y1), fill=(30, 30, 30) if t.dark else (255, 255, 255))
    lh = ctx.line_h(12, 1.55)
    y = y0 + tb + ctx.px(10)
    n = 1
    padding_lines = tc.code_benign(ctx.rng) if ctx.rng.random() < 0.5 else []
    all_lines = padding_lines + [""] + lines if padding_lines else lines
    for line in all_lines:
        if y > y1 - ctx.px(40):
            break
        ctx.text(ex0 + ctx.px(8), y, f"{n:>3}", 12, "mono", fill=(110, 118, 129), record=False)
        code_line(ctx, ex0 + ctx.px(52), y, line, 12, x1 - ctx.px(10))
        y += lh
        n += 1
    sb = ctx.px(22)
    ctx.rect((x0, y1 - sb, x1, y1), fill=(0, 122, 204))
    lang = {"py": "Python", "js": "JavaScript", "sql": "SQL", "c": "C", "ps1": "PowerShell", "sh": "Shell Script", "vba": "VBA"}
    ctx.text(x0 + ctx.px(12), y1 - sb + ctx.px(5), f"main   Ln {ctx.rng.randint(1, 120)}, Col {ctx.rng.randint(1, 40)}   UTF-8   {lang.get(filename.rsplit('.', 1)[-1], 'Plain Text')}", 10, fill=(255, 255, 255))


def app_terminal(ctx: Ctx, b: Box, cmds: List[Tuple[str, List[str]]]) -> None:
    x0, y0, x1, y1 = b
    bg = ctx.rng.choice([(12, 12, 12), (48, 10, 36), (1, 36, 86), (40, 42, 54), (0, 43, 54)])
    ctx.rect(b, fill=bg)
    user = ctx.rng.choice(["steven", "user", "admin", "dev", "root", "lab"])
    host = ctx.rng.choice(["laptop", "ubuntu", "workstation", "gpu-node", "DESKTOP-7KQ2"])
    win = ctx.rng.random() < 0.35
    lh = ctx.line_h(12, 1.5)
    y = y0 + ctx.px(8)
    size = 12
    fmono = ctx.font(size, "mono")
    if win:
        ctx.text(x0 + ctx.px(10), y, "Windows PowerShell", size, "mono", fill=(204, 204, 204))
        y += lh * 2
    for cmd, outs in cmds:
        if y > y1 - lh:
            break
        if win:
            prompt = f"PS C:\\Users\\{user}> "
            w = ctx.text(x0 + ctx.px(10), y, prompt, size, "mono", fill=(204, 204, 204), record=False)
        else:
            p1 = f"{user}@{host}"
            w = ctx.text(x0 + ctx.px(10), y, p1, size, "mono", fill=(78, 201, 79), record=False)
            w += ctx.text(x0 + ctx.px(10) + w, y, ":", size, "mono", fill=(204, 204, 204), record=False)
            w += ctx.text(x0 + ctx.px(10) + w, y, "~/project$ ", size, "mono", fill=(86, 156, 214), record=False)
            prompt = f"{p1}:~/project$ "
        # wrap long commands
        avail = (x1 - x0) - ctx.px(20) - w
        chars = max(10, int(avail / max(1.0, ctx.d.textlength("m", font=fmono))))
        first, rest = cmd[:chars], cmd[chars:]
        ctx.d.text((x0 + ctx.px(10) + w, y), first, font=fmono, fill=(240, 240, 240))
        ctx.texts.append((y, x0 + ctx.px(10), prompt + first))
        y += lh
        full_chars = max(10, int(((x1 - x0) - ctx.px(20)) / max(1.0, ctx.d.textlength("m", font=fmono))))
        while rest and y < y1 - lh:
            seg, rest = rest[:full_chars], rest[full_chars:]
            ctx.text(x0 + ctx.px(10), y, seg, size, "mono", fill=(240, 240, 240))
            y += lh
        for o in outs:
            if y > y1 - lh:
                break
            ctx.text(x0 + ctx.px(10), y, o, size, "mono", fill=(190, 190, 190), max_w=(x1 - x0) - ctx.px(20))
            y += lh
    if y < y1 - lh:
        prompt = f"PS C:\\Users\\{user}> " if win else f"{user}@{host}:~/project$ "
        w = ctx.text(x0 + ctx.px(10), y, prompt, size, "mono", fill=(78, 201, 79) if not win else (204, 204, 204))
        ctx.rect((x0 + ctx.px(10) + w, y, x0 + ctx.px(18) + w, y + ctx.px(14)), fill=(240, 240, 240))


EXT_COLORS = {"pdf": (217, 48, 37), "exe": (96, 125, 139), "zip": (255, 179, 0), "jpg": (67, 160, 71),
              "png": (67, 160, 71), "docx": (43, 87, 154), "xlsx": (33, 115, 70), "apk": (61, 220, 132),
              "mp3": (142, 36, 170), "iso": (120, 120, 120)}


def app_files(ctx: Ctx, b: Box, files: List[str]) -> None:
    x0, y0, x1, y1 = b
    t = ctx.t
    tb = ctx.px(40)
    ctx.rect((x0, y0, x1, y0 + tb), fill=t.panel)
    ctx.text(x0 + ctx.px(16), y0 + ctx.px(12), ctx.rng.choice(["Home > Downloads", "This PC > Downloads", "Downloads"]), 12)
    input_box(ctx, x1 - ctx.px(230), y0 + ctx.px(6), ctx.px(210), "Search Downloads", 11)
    sw = 0 if ctx.compact else (x1 - x0) * 0.18
    if sw:
        ctx.rect((x0, y0 + tb, x0 + sw, y1), fill=t.panel)
        sy = y0 + tb + ctx.px(16)
        for item in ["Home", "Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", "Trash"]:
            ctx.text(x0 + ctx.px(20), sy, item, 12, "bold" if item == "Downloads" else "sans")
            sy += ctx.px(28)
    lx0 = x0 + sw + ctx.px(16)
    y = y0 + tb + ctx.px(12)
    cols = [("Name", 0.0), ("Size", 0.55), ("Modified", 0.7)] if not ctx.compact else [("Name", 0.0), ("Size", 0.7)]
    lw = x1 - lx0 - ctx.px(16)
    for label, frac in cols:
        ctx.text(lx0 + frac * lw, y, label, 11, "bold", fill=t.muted)
    y += ctx.px(24)
    ctx.d.line([(lx0, y - ctx.px(4)), (x1 - ctx.px(16), y - ctx.px(4))], fill=t.border)
    for i, fn in enumerate(files):
        if y > y1 - ctx.px(30):
            break
        if i == 0 and ctx.rng.random() < 0.7:
            ctx.rect((lx0 - ctx.px(6), y - ctx.px(4), x1 - ctx.px(16), y + ctx.px(22)), fill=(204, 232, 255) if not t.dark else (38, 79, 120))
        ext = fn.rsplit(".", 1)[-1].lower()
        ctx.rect((lx0, y, lx0 + ctx.px(16), y + ctx.px(18)), fill=EXT_COLORS.get(ext, (150, 150, 150)))
        ctx.text(lx0 + ctx.px(26), y + ctx.px(2), fn, 12, max_w=lw * 0.5)
        ctx.text(lx0 + cols[1][1] * lw, y + ctx.px(2), tc.file_size(ctx.rng), 11, fill=t.muted)
        if len(cols) > 2:
            ctx.text(lx0 + cols[2][1] * lw, y + ctx.px(2), f"{ctx.rng.randint(1, 28)}/11/2026 {ctx.rng.randint(0, 23):02d}:{ctx.rng.randint(0, 59):02d}", 11, fill=t.muted)
        y += ctx.px(30)


# --------------------------------------------------------------------------- #
# Activity renderers: (ctx, content_box, threat) -> url | None
# --------------------------------------------------------------------------- #
def _tabs(ctx: Ctx, first: str) -> List[str]:
    return [first] + [tc.headline(ctx.rng) for _ in range(ctx.rng.randint(0, 4))]


def _scam_domain(ctx: Ctx) -> str:
    rng = ctx.rng
    if rng.random() < 0.3:
        return tc.lookalike_domain(rng, rng.choice(["Microsoft", "Apple", "Coinbase", "Amazon"]))
    return f"{tc.pick(rng, ['alert', 'support', 'security', 'helpdesk', 'pc-fix', 'reward', 'winner', 'promo'])}-{tc.rand_token(rng, 5, 'abcdefghijklmnopqrstuvwxyz0123456789')}.{tc.pick(rng, tc.SUSPICIOUS_TLDS)}"


def render_web_browsing(ctx: Ctx, b: Box, threat: str) -> Optional[str]:
    rng = ctx.rng
    if threat == "phishing":
        brand = tc.brand(rng)
        url = tc.phishing_url(rng, brand)
        page = tc.login_page(rng, brand, phishing=True)
        lines = list(page["lines"])
        if rng.random() < 0.25:  # some phishing pages are visually clean: only the URL betrays them
            lines[1] = "Use your account to continue."
        pb = browser(ctx, b, url, _tabs(ctx, page["title"]))
        page_login(ctx, pb, brand, lines, warn=lines[1] != "Use your account to continue.")
        return url
    if threat == "scam":
        url = f"{tc.pick(rng, ['http', 'https'])}://{_scam_domain(ctx)}/{tc.pick(rng, ['', 'alert', 'claim', 'win', 'promo/index.html'])}"
        if rng.random() < 0.5:
            scam = tc.tech_support_scam(rng)
            pb = browser(ctx, b, url, _tabs(ctx, scam["title"]))
            if rng.random() < 0.5:
                page_full_warning(ctx, pb, scam)
            else:
                page_article(ctx, pb, tc.benign_domain(rng))
                modal(ctx, pb, rng.uniform(0.5, 0.75), rng.uniform(0.45, 0.65), scam["title"], scam["lines"],
                      (200, 20, 20), (("Call Support", (200, 20, 20)), ("OK", (90, 90, 90))))
        else:
            scam = tc.giveaway_scam(rng)
            pb = browser(ctx, b, url, _tabs(ctx, scam["title"]))
            page_giveaway(ctx, pb, scam)
        return url
    if threat == "malware_download":
        upd = tc.fake_update(rng)
        url = tc.malicious_download_url(rng, "")[:-1] if rng.random() < 0.5 else f"https://{_scam_domain(ctx)}/watch"
        pb = browser(ctx, b, url, _tabs(ctx, upd["title"]))
        page_article(ctx, pb, tc.benign_domain(rng)) if rng.random() < 0.5 else page_video(ctx, pb, "stream", tc.video_title_benign(rng), False)
        modal(ctx, pb, rng.uniform(0.45, 0.7), rng.uniform(0.4, 0.6), upd["title"], upd["lines"][:2],
              rng.choice([(255, 140, 0), (0, 120, 212), (200, 20, 20)]), ((upd["lines"][1], (22, 163, 74)),))
        if rng.random() < 0.6:
            download_bar(ctx, pb, upd["filename"], tc.file_size(rng), warn=True)
        return url
    if threat == "suspicious_command":
        cf = tc.clickfix(rng)
        url = f"https://{tc.benign_domain(rng) if rng.random() < 0.4 else _scam_domain(ctx)}/{tc.pick(rng, ['', 'verify', 'cdn-cgi/check', 'captcha'])}"
        pb = browser(ctx, b, url, _tabs(ctx, "Just a moment..."))
        page_article(ctx, pb, tc.benign_domain(rng))
        modal(ctx, pb, rng.uniform(0.5, 0.75), rng.uniform(0.55, 0.75), cf["title"], cf["lines"], (60, 60, 60),
              (("Verify", (26, 115, 232)),))
        return url
    # benign
    kind = rng.random()
    if kind < 0.18:
        brand = tc.brand(rng)
        url = f"https://{rng.choice(['accounts.', 'login.', 'www.', ''])}{tc.brand_domain(brand)}/{rng.choice(['signin', 'login', ''])}"
        page = tc.login_page(rng, brand, phishing=False)
        pb = browser(ctx, b, url, _tabs(ctx, page["title"]))
        page_login(ctx, pb, brand, list(page["lines"]), warn=False)
        return url
    if kind < 0.35:
        q = tc.pick(rng, tc.TOPICS)
        url = f"https://www.{rng.choice(['google.com', 'bing.com', 'duckduckgo.com'])}/search?q={q.replace(' ', '+')}"
        pb = browser(ctx, b, url, _tabs(ctx, f"{q} - Search"))
        page_search(ctx, pb, q)
        return url
    if kind < 0.47:
        site = tc.benign_domain(rng)
        url = tc.benign_url(rng, site)
        pb = browser(ctx, b, url, _tabs(ctx, site))
        page_shop(ctx, pb, site)
        return url
    site = tc.benign_domain(rng)
    url = tc.benign_url(rng, site)
    pb = browser(ctx, b, url, _tabs(ctx, tc.headline(rng)))
    page_article(ctx, pb, site)
    r = rng.random()
    if r < 0.15:
        n = tc.benign_notice(rng)
        modal(ctx, pb, rng.uniform(0.45, 0.65), rng.uniform(0.3, 0.45), n["title"], n["lines"][:1], ctx.t.accent,
              ((n["lines"][1], ctx.t.accent),), dim=rng.random() < 0.5)
    elif r < 0.25:
        fn = tc.benign_file(rng)
        download_bar(ctx, pb, fn, tc.file_size(rng), warn=False)
    return url


def render_video_streaming(ctx: Ctx, b: Box, threat: str) -> Optional[str]:
    rng = ctx.rng
    scam = threat == "scam"
    title = tc.video_title_scam(rng) if scam else tc.video_title_benign(rng)
    r = rng.random()
    if r < 0.6:
        site = rng.choice(["youtube.com", "vimeo.com", "twitch.tv", "dailymotion.com"])
        if scam and rng.random() < 0.4:
            site = _scam_domain(ctx)
        url = f"https://www.{site}/watch?v={tc.rand_token(rng, 11)}"
        pb = browser(ctx, b, url, _tabs(ctx, title))
        page_video(ctx, pb, site, title, scam)
        return url
    if r < 0.8 or ctx.compact:  # fullscreen video
        video_player(ctx, b, scam)
        if rng.random() < 0.5:
            ctx.text(b[0] + ctx.px(16), b[1] + ctx.px(14), title, 15, "bold", fill=(255, 255, 255), max_w=(b[2] - b[0]) * 0.8)
        return None
    # desktop media player app
    x0, y0, x1, y1 = b
    ctx.rect(b, fill=(24, 24, 24))
    video_player(ctx, (x0, y0, x1, y1 - ctx.px(30)), scam)
    ctx.text(x0 + ctx.px(12), y1 - ctx.px(22), f"{title[:60]}.mp4", 11, fill=(200, 200, 200), max_w=(x1 - x0) * 0.8)
    return None


def render_messaging(ctx: Ctx, b: Box, threat: str) -> Optional[str]:
    rng = ctx.rng
    msgs: List[Tuple[bool, str]] = [(rng.random() < 0.5, tc.chat_benign(rng)) for _ in range(rng.randint(2, 6))]
    attachment = None
    contact = tc.name(rng)
    if threat == "phishing":
        contact = rng.choice([contact, tc.phone(rng), rng.choice(["DHL Express", "Amazon", "PayPal", "Bank Alert"])])
        msgs = msgs[: rng.randint(0, 2)] + [(False, tc.chat_phish(rng))]
    elif threat == "scam":
        contact = rng.choice([contact, tc.phone(rng)])
        msgs = msgs[: rng.randint(0, 2)] + [(False, tc.chat_scam(rng))]
    elif threat == "malware_download":
        m = tc.chat_malware(rng)
        msgs = msgs[: rng.randint(0, 3)] + [(False, m)]
        if "📎" in m:
            attachment = m.split("📎")[-1].strip()
    app_chat(ctx, b, msgs, contact, attachment)
    return None


def render_email(ctx: Ctx, b: Box, threat: str) -> Optional[str]:
    rng = ctx.rng
    email = {"phishing": tc.email_phish, "scam": tc.email_scam, "malware_download": tc.email_malware}.get(threat, tc.email_benign)(rng)
    url = None
    if rng.random() < 0.6 and not ctx.compact:
        url = f"https://{rng.choice(['mail.google.com/mail/u/0/#inbox', 'outlook.live.com/mail/0/inbox', 'mail.proton.me/u/0/inbox'])}"
        b = browser(ctx, b, url, _tabs(ctx, "Inbox"))
    app_email(ctx, b, email, url_button=threat == "phishing" and rng.random() < 0.6)
    return url


def render_document_editing(ctx: Ctx, b: Box, threat: str) -> Optional[str]:
    app_document(ctx, b)
    return None


def render_code_editor(ctx: Ctx, b: Box, threat: str) -> Optional[str]:
    rng = ctx.rng
    if threat == "suspicious_command":
        lines = tc.code_suspicious(rng)
        fn = rng.choice(["update.py", "helper.ps1", "install.sh", "macro.vba", "run.py"])
    else:
        lines = tc.code_benign(rng)
        fn = rng.choice(["model.py", "train.py", "server.js", "query.sql", "main.c", "utils.py"])
    app_code(ctx, b, lines, fn)
    return None


def render_terminal(ctx: Ctx, b: Box, threat: str) -> Optional[str]:
    cmds = tc.terminal_suspicious(ctx.rng) if threat == "suspicious_command" else tc.terminal_benign(ctx.rng)
    app_terminal(ctx, b, cmds)
    return None


def render_social_media(ctx: Ctx, b: Box, threat: str) -> Optional[str]:
    rng = ctx.rng
    posts = [tc.social_post_benign(rng) for _ in range(rng.randint(2, 4))]
    dm = None
    if threat == "scam":
        posts.insert(rng.randint(0, 1), tc.social_post_scam(rng))
    elif threat == "phishing":
        dm = tc.social_dm_phish(rng)
    elif rng.random() < 0.3:
        dm = tc.chat_benign(rng)
    site = rng.choice(["x.com", "facebook.com", "instagram.com", "linkedin.com", "reddit.com", "threads.net", "mastodon.social"])
    url = f"https://{site}/{rng.choice(['home', '', 'feed', 'explore'])}"
    if not ctx.compact or rng.random() < 0.3:
        b = browser(ctx, b, url, _tabs(ctx, site.split('.')[0].title()))
    else:
        url = None
    page_social(ctx, b, posts, dm)
    return url


def render_file_download(ctx: Ctx, b: Box, threat: str) -> Optional[str]:
    rng = ctx.rng
    bad = threat == "malware_download"
    target = tc.malicious_file(rng) if bad else tc.benign_file(rng)
    if ctx.compact:  # mobile browser download prompt
        src = tc.malicious_download_url(rng, target) if bad else f"https://{tc.BENIGN_EXE_SOURCES.get(target, tc.benign_domain(rng))}/download"
        pb = browser(ctx, b, src, [])
        page_article(ctx, pb, tc.benign_domain(rng))
        lines = [f"{target} ({tc.file_size(rng)})"]
        if target.endswith(".apk"):
            lines.append("For your security, your phone is not allowed to install unknown apps from this source." if bad
                         else "Download complete. Open with Package Installer?")
        modal(ctx, pb, 0.9, 0.38, "Download file?", lines, ctx.t.accent, (("Cancel", (120, 120, 120)), ("Download", ctx.t.accent)))
        return src
    if rng.random() < 0.5:
        files = [target] + [tc.benign_file(rng) for _ in range(rng.randint(5, 12))]
        app_files(ctx, b, files)
        if rng.random() < 0.5:
            host = tc.malicious_download_url(rng, target).split("/")[2] if bad else tc.BENIGN_EXE_SOURCES.get(target, tc.benign_domain(rng))
            lines = [f"Do you want to run this file?", f"Name: {target}", f"Publisher: {'Unknown Publisher' if bad else rng.choice(['Python Software Foundation', 'Microsoft Corporation', 'Zoom Video Communications', 'Verified publisher'])}",
                     f"From: {host}"]
            modal(ctx, b, rng.uniform(0.4, 0.55), rng.uniform(0.4, 0.55), "Open File - Security Warning", lines,
                  (240, 240, 240), (("Run", ctx.t.accent), ("Cancel", (120, 120, 120))), dim=False, title_color=(20, 20, 20))
        return None
    src = tc.malicious_download_url(rng, target) if bad else f"https://{tc.BENIGN_EXE_SOURCES.get(target, tc.benign_domain(rng))}/downloads/{target}"
    pb = browser(ctx, b, src, _tabs(ctx, "Downloads"))
    x0, y0, x1, y1 = pb
    ctx.rect(pb, fill=ctx.t.bg)
    ctx.text(x0 + ctx.px(30), y0 + ctx.px(24), "Downloads", 20, "bold")
    y = y0 + ctx.px(70)
    entries = [(target, src)] + [(tc.benign_file(rng), tc.benign_url(rng)) for _ in range(rng.randint(2, 5))]
    for i, (fn, u) in enumerate(entries):
        if y > y1 - ctx.px(80):
            break
        ctx.rrect((x0 + ctx.px(30), y, x1 - ctx.px(30), y + ctx.px(64)), ctx.px(8), fill=ctx.t.panel)
        ext = fn.rsplit(".", 1)[-1].lower()
        ctx.rect((x0 + ctx.px(44), y + ctx.px(16), x0 + ctx.px(68), y + ctx.px(48)), fill=EXT_COLORS.get(ext, (150, 150, 150)))
        ctx.text(x0 + ctx.px(82), y + ctx.px(10), fn, 13, "bold", max_w=(x1 - x0) * 0.6)
        ctx.text(x0 + ctx.px(82), y + ctx.px(30), u, 10, fill=ctx.t.muted, max_w=(x1 - x0) * 0.6)
        if i == 0 and (bad or fn.endswith((".exe", ".msi"))):
            ctx.text(x0 + ctx.px(82), y + ctx.px(45), "This file may be dangerous." if bad else "This type of file can harm your computer.", 10, fill=(217, 48, 37))
        y += ctx.px(76)
    return src


RENDERERS: Dict[str, Callable[[Ctx, Box, str], Optional[str]]] = {
    "web_browsing": render_web_browsing,
    "video_streaming": render_video_streaming,
    "messaging": render_messaging,
    "email": render_email,
    "document_editing": render_document_editing,
    "code_editor": render_code_editor,
    "terminal": render_terminal,
    "social_media": render_social_media,
    "file_download": render_file_download,
}
assert set(RENDERERS) == set(ACTIVITY_CLASSES)

MOBILE_ACTIVITIES = ["web_browsing", "video_streaming", "messaging", "email", "social_media", "file_download"]
APP_TITLES = {"web_browsing": "Browser", "video_streaming": "Media Player", "messaging": "Messages", "email": "Mail",
              "document_editing": "Document1 - Word", "code_editor": "Visual Studio Code", "terminal": "Terminal",
              "social_media": "Browser", "file_download": "Files"}


# --------------------------------------------------------------------------- #
# Scene composition
# --------------------------------------------------------------------------- #
def wallpaper(ctx: Ctx, w: int, h: int) -> None:
    ctx.img.paste(procedural_photo(ctx.rng, w, h), (0, 0))


def desktop_scene(ctx: Ctx, w: int, h: int, activity: str, threat: str) -> Optional[str]:
    rng = ctx.rng
    wallpaper(ctx, w, h)
    style = rng.choice(["win", "mac", "linux"])
    top = ctx.px(24) if style in ("mac", "linux") else 0
    bottom = h - (ctx.px(40) if style == "win" else 0)
    for _ in range(rng.randint(0, 2)):  # distractor windows behind the main one
        dw, dh = rng.uniform(0.3, 0.6) * w, rng.uniform(0.3, 0.6) * h
        dx, dy = rng.uniform(0, w - dw), rng.uniform(top, max(top + 1, bottom - dh))
        cb = window(ctx, _clip_box((dx, dy, dx + dw, dy + dh)), tc.headline(rng), style)
        ctx.bars(cb[0] + ctx.px(16), cb[1] + ctx.px(16), (cb[2] - cb[0]) * 0.7, 6)
    if rng.random() < 0.65:
        main = (0, top, w, bottom)
    else:
        mw, mh = rng.uniform(0.7, 0.95) * w, rng.uniform(0.75, 0.98) * (bottom - top)
        mx, my = rng.uniform(0, w - mw), rng.uniform(top, bottom - mh)
        main = _clip_box((mx, my, mx + mw, my + mh))
    content = window(ctx, main, APP_TITLES[activity], style)
    url = RENDERERS[activity](ctx, content, threat)
    clock = f"{rng.randint(1, 12)}:{rng.randint(0, 59):02d} {rng.choice(['AM', 'PM'])}"
    if style == "win":
        ctx.rect((0, bottom, w, h), fill=(32, 32, 32) if rng.random() < 0.7 else (230, 230, 235))
        for i in range(rng.randint(5, 10)):
            ctx.rrect((w / 2 - ctx.px(150) + i * ctx.px(32), bottom + ctx.px(8), w / 2 - ctx.px(126) + i * ctx.px(32), bottom + ctx.px(32)), ctx.px(4), fill=tuple(rng.randint(60, 230) for _ in range(3)))
        ctx.text(w - ctx.px(80), bottom + ctx.px(12), clock, 11, fill=(255, 255, 255))
    else:
        ctx.rect((0, 0, w, top), fill=(240, 240, 240) if style == "mac" else (20, 20, 20))
        fg = (20, 20, 20) if style == "mac" else (240, 240, 240)
        ctx.text(ctx.px(14), ctx.px(5), rng.choice(["File", "Activities"]) if style == "linux" else APP_TITLES[activity].split(" - ")[0], 11, "bold", fill=fg)
        ctx.text(w - ctx.px(90) if style == "mac" else w / 2 - ctx.px(30), ctx.px(5), clock, 11, fill=fg)
    if rng.random() < 0.12:  # notification toast
        tw, th = ctx.px(300), ctx.px(70)
        tb = (w - tw - ctx.px(14), bottom - th - ctx.px(14), w - ctx.px(14), bottom - ctx.px(14))
        ctx.occlude(tb)
        ctx.rrect(tb, ctx.px(8), fill=ctx.t.panel, outline=ctx.t.border)
        ctx.text(tb[0] + ctx.px(14), tb[1] + ctx.px(10), rng.choice(["Messages", "Calendar", "Slack", "Mail"]), 12, "bold")
        ctx.text(tb[0] + ctx.px(14), tb[1] + ctx.px(30), tc.chat_benign(rng), 11, fill=ctx.t.muted, max_w=tw - ctx.px(28))
    return url


def mobile_scene(ctx: Ctx, w: int, h: int, activity: str, threat: str) -> Optional[str]:
    rng = ctx.rng
    ctx.compact = True
    ctx.rect((0, 0, w, h), fill=ctx.t.bg)
    sb = ctx.px(26)
    ctx.rect((0, 0, w, sb), fill=ctx.t.panel if rng.random() < 0.5 else ctx.t.bg)
    ctx.text(ctx.px(14), ctx.px(6), f"{rng.randint(1, 12)}:{rng.randint(0, 59):02d}", 11, "bold")
    ctx.rect((w - ctx.px(36), ctx.px(8), w - ctx.px(14), ctx.px(18)), outline=ctx.t.fg)
    ctx.rect((w - ctx.px(34), ctx.px(10), w - ctx.px(34) + ctx.px(18) * rng.uniform(0.2, 1), ctx.px(16)), fill=ctx.t.fg)
    for i in range(4):
        ctx.rect((w - ctx.px(70) + i * ctx.px(6), ctx.px(18) - i * ctx.px(3), w - ctx.px(66) + i * ctx.px(6), ctx.px(18)), fill=ctx.t.fg)
    nb = ctx.px(30)
    content = (0, sb, w, h - nb)
    url = RENDERERS[activity](ctx, content, threat)
    ctx.rect((0, h - nb, w, h), fill=ctx.t.bg)
    ctx.rrect((w / 2 - ctx.px(50), h - nb / 2 - ctx.px(2), w / 2 + ctx.px(50), h - nb / 2 + ctx.px(2)), ctx.px(2), fill=ctx.t.muted)
    return url


@dataclass
class ScreenSample:
    image: Image.Image
    text: str
    url: Optional[str]
    activity: str
    threat: str
    device: str
    meta: Dict[str, object] = field(default_factory=dict)


class ScreenGenerator:
    """Renders labelled synthetic screens.

    Args:
        width, height: desktop resolution (mobile frames use the transposed size).
        mobile_p: probability of a mobile frame when the activity exists on mobile.
        seed: base seed; ``generate(i)`` is a pure function of ``(seed, i)``.
        ui_scale: (min, max) DPI scaling factor sampled per screen.
    """

    def __init__(self, width: int = 640, height: int = 360, mobile_p: float = 0.2, seed: int = 0,
                 ui_scale: Tuple[float, float] = (0.9, 1.3)):
        self.width, self.height = width, height
        self.mobile_p = mobile_p
        self.seed = seed
        self.ui_scale = ui_scale

    def _rng(self, index: int) -> random.Random:
        return random.Random((self.seed * 1_000_003 + index) & 0xFFFFFFFF)

    def generate(self, index: int, **kwargs) -> ScreenSample:
        return self.sample(self._rng(index), **kwargs)

    def sample(self, rng: Optional[random.Random] = None, activity: Optional[str] = None,
               threat: Optional[str] = None, device: Optional[str] = None,
               content_image: Optional[Image.Image] = None) -> ScreenSample:
        rng = rng or random.Random()
        if activity is None:
            activity = rng.choice(MEDIA_ACTIVITIES if content_image is not None else ACTIVITY_CLASSES)
        if threat is None:
            prior = THREAT_COMPATIBILITY[activity]
            threat = rng.choices(list(prior.keys()), weights=list(prior.values()))[0]
        if device is None:
            device = "mobile" if (activity in MOBILE_ACTIVITIES and rng.random() < self.mobile_p) else "desktop"
        if device == "mobile":
            w, h = self.height, self.width
            scale = (w / 400.0) * rng.uniform(*self.ui_scale)
        else:
            w, h = self.width, self.height
            scale = (h / 720.0) * rng.uniform(*self.ui_scale)
        img = Image.new("RGB", (w, h), (0, 0, 0))
        ctx = Ctx(img, rng, make_theme(rng), FontBook(rng), scale, content_image)
        url = (mobile_scene if device == "mobile" else desktop_scene)(ctx, w, h, activity, threat)
        return ScreenSample(image=img, text=ctx.final_text(), url=url, activity=activity, threat=threat,
                            device=device, meta={"scale": round(scale, 3), "theme": "dark" if ctx.t.dark else "light"})
