"""Image preprocessing shared by training and inference (no train/serve skew).

Screens come in many aspect ratios (16:9 laptops, 9:19.5 phones, ultrawide
monitors).  Squashing them into a fixed size distorts UI layout, which is the
main visual cue for activity recognition, so frames are *letterboxed*:
resized to fit and padded.
"""
from __future__ import annotations

from typing import Tuple

import numpy as np
from PIL import Image

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def letterbox(img: Image.Image, size_hw: Tuple[int, int], fill: Tuple[int, int, int] = (0, 0, 0)) -> Image.Image:
    th, tw = size_hw
    img = img.convert("RGB")
    s = min(tw / img.width, th / img.height)
    nw, nh = max(1, round(img.width * s)), max(1, round(img.height * s))
    resized = img.resize((nw, nh), Image.BILINEAR, reducing_gap=2.0 if s < 0.5 else None)
    if (nw, nh) == (tw, th):
        return resized
    canvas = Image.new("RGB", (tw, th), fill)
    canvas.paste(resized, ((tw - nw) // 2, (th - nh) // 2))
    return canvas


def to_uint8_chw(img: Image.Image, size_hw: Tuple[int, int]) -> np.ndarray:
    """Letterbox and return a uint8 CHW array (compact for caching)."""
    return np.ascontiguousarray(np.asarray(letterbox(img, size_hw), dtype=np.uint8).transpose(2, 0, 1))


def normalize_uint8(chw: np.ndarray) -> np.ndarray:
    """uint8 CHW (or NCHW) -> float32 normalised with ImageNet statistics."""
    x = chw.astype(np.float32) / 255.0
    shape = (1, 3, 1, 1) if x.ndim == 4 else (3, 1, 1)
    return (x - IMAGENET_MEAN.reshape(shape)) / IMAGENET_STD.reshape(shape)


def preprocess(img: Image.Image, size_hw: Tuple[int, int]) -> np.ndarray:
    """PIL image -> float32 CHW tensor data ready for the model."""
    return normalize_uint8(to_uint8_chw(img, size_hw))
