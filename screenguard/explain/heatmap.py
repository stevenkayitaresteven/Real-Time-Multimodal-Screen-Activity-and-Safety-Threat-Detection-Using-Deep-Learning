"""Draw a coarse score map (one value per visual token) over the original screenshot. NumPy and Pillow only."""
from __future__ import annotations

from typing import Tuple

import numpy as np
from PIL import Image


def jet(x: np.ndarray) -> np.ndarray:
    """Map [0,1] -> RGB uint8 (approximation of the 'jet' colormap)."""
    r = np.clip(1.5 - np.abs(4 * x - 3), 0, 1)
    g = np.clip(1.5 - np.abs(4 * x - 2), 0, 1)
    b = np.clip(1.5 - np.abs(4 * x - 1), 0, 1)
    return (np.stack([r, g, b], -1) * 255).astype(np.uint8)


def letterbox_geometry(w: int, h: int, size_hw: Tuple[int, int]):
    """Where a ``w x h`` image lands inside the letterboxed model input: ``(x0, y0, width, height)``."""
    th, tw = size_hw
    s = min(tw / w, th / h)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    return (tw - nw) // 2, (th - nh) // 2, nw, nh


def overlay(image: Image.Image, cam: np.ndarray, img_size: Tuple[int, int], alpha: float = 0.45):
    """Upsample ``cam`` (a grid over the model input, any scale) to ``image`` and blend it in as a heat map.

    Returns ``(overlay, heat)`` where ``heat`` is the [0,1] map at the image's resolution."""
    cam = np.asarray(cam, dtype=np.float32)
    cam = cam / cam.max() if cam.max() > 0 else np.zeros_like(cam)
    th, tw = img_size
    cam_img = Image.fromarray((cam * 255).astype(np.uint8)).resize((tw, th), Image.BILINEAR)
    ox, oy, nw, nh = letterbox_geometry(image.width, image.height, img_size)
    cam_img = cam_img.crop((ox, oy, ox + nw, oy + nh)).resize(image.size, Image.BILINEAR)
    heat = np.asarray(cam_img, dtype=np.float32) / 255.0
    base = np.asarray(image.convert("RGB"), dtype=np.float32)
    out = base * (1 - alpha * heat[..., None]) + jet(heat).astype(np.float32) * alpha * heat[..., None]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)), heat
