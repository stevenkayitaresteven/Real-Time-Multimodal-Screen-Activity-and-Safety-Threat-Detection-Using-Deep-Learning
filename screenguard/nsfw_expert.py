"""Pretrained NSFW expert for the ``nsfw`` task (safe / suggestive / explicit).

The multi-task network has an NSFW head, but training it needs a licensed,
ethically sourced dataset (see docs/DATASETS.md), which this repository does
not ship. Until such a head is trained, the analyser can delegate the NSFW
decision to an *expert*: an off-the-shelf detector whose region detections are
mapped onto the project's three-class label space.

:class:`NudeNetExpert` wraps the open-source NudeNet 320n ONNX detector
(``pip install nudenet``). Screens contain small media inside large UI, so a
single 320x320 pass over a whole 1440x900 frame would miss most images. The
frame is therefore scanned at two scales: once whole and once as an
overlapping grid of tiles. Region detections are combined with a noisy-OR::

    s_explicit   = 1 - prod(1 - w_c * score)   over explicit-region detections
    s_suggestive = 1 - prod(1 - w_c * score)   over suggestive-region detections
    p(explicit)   = s_explicit
    p(suggestive) = (1 - s_explicit) * s_suggestive
    p(safe)       = 1 - p(explicit) - p(suggestive)

The returned regions (normalised boxes) let a UI blur only the offending area.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

NSFW_CLASSES = ["safe", "suggestive", "explicit"]

# Detector class -> (target class, weight). Weights encode how strongly a region implies the class.
REGION_MAP: Dict[str, Tuple[str, float]] = {
    "FEMALE_GENITALIA_EXPOSED": ("explicit", 1.0),
    "MALE_GENITALIA_EXPOSED": ("explicit", 1.0),
    "ANUS_EXPOSED": ("explicit", 1.0),
    "FEMALE_BREAST_EXPOSED": ("explicit", 0.95),
    "BUTTOCKS_EXPOSED": ("explicit", 0.8),
    "FEMALE_GENITALIA_COVERED": ("suggestive", 0.9),
    "FEMALE_BREAST_COVERED": ("suggestive", 0.8),
    "BUTTOCKS_COVERED": ("suggestive", 0.75),
    "ANUS_COVERED": ("suggestive", 0.8),
    "BELLY_EXPOSED": ("suggestive", 0.45),
    "MALE_BREAST_EXPOSED": ("suggestive", 0.35),
    "ARMPITS_EXPOSED": ("suggestive", 0.2),
}


@dataclass
class NSFWRegion:
    label: str          # detector class, e.g. FEMALE_BREAST_COVERED
    category: str       # suggestive | explicit
    score: float
    box: Tuple[float, float, float, float]  # x0, y0, x1, y1 normalised to [0, 1]


@dataclass
class NSFWResult:
    probs: np.ndarray                      # [safe, suggestive, explicit]
    regions: List[NSFWRegion] = field(default_factory=list)
    latency_ms: float = 0.0
    engine: str = "none"

    @property
    def label(self) -> str:
        return NSFW_CLASSES[int(np.argmax(self.probs))]


def regions_to_probs(regions: Sequence[NSFWRegion]) -> np.ndarray:
    """Noisy-OR combination of weighted region scores into [safe, suggestive, explicit]."""
    keep = {"explicit": 1.0, "suggestive": 1.0}
    for r in regions:
        w = REGION_MAP.get(r.label, (r.category, 1.0))[1]
        keep[r.category] *= 1.0 - min(1.0, max(0.0, w * r.score))
    s_exp, s_sug = 1.0 - keep["explicit"], 1.0 - keep["suggestive"]
    p_exp = s_exp
    p_sug = (1.0 - s_exp) * s_sug
    return np.array([max(0.0, 1.0 - p_exp - p_sug), p_sug, p_exp], dtype=np.float64)


def tile_boxes(w: int, h: int, cols: int, rows: int, overlap: float = 0.15) -> List[Tuple[int, int, int, int]]:
    """Overlapping grid of (x0, y0, x1, y1) tiles covering a w x h frame."""
    tw, th = w / (cols - (cols - 1) * overlap), h / (rows - (rows - 1) * overlap)
    sx, sy = tw * (1 - overlap), th * (1 - overlap)
    out = []
    for r in range(rows):
        for c in range(cols):
            x0, y0 = int(round(c * sx)), int(round(r * sy))
            out.append((x0, y0, min(w, int(round(x0 + tw))), min(h, int(round(y0 + th)))))
    return out


def _nms(regions: List[NSFWRegion], iou_thr: float = 0.5) -> List[NSFWRegion]:
    def iou(a, b):
        ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
        iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
        inter = ix * iy
        ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
        return inter / ua if ua > 0 else 0.0

    out: List[NSFWRegion] = []
    for r in sorted(regions, key=lambda r: -r.score):
        if all(o.label != r.label or iou(o.box, r.box) < iou_thr for o in out):
            out.append(r)
    return out


class NudeNetExpert:
    """NudeNet 320n detector scanned over the whole frame plus an overlapping tile grid."""

    name = "nudenet-320n"

    def __init__(self, grid: Tuple[int, int] = (3, 2), min_score: float = 0.3, max_side: int = 1600,
                 detector: Optional[Callable] = None):
        self.grid, self.min_score, self.max_side = grid, min_score, max_side
        if detector is None:
            from nudenet import NudeDetector  # optional dependency: pip install nudenet

            nd = NudeDetector()
            detector = nd.detect_batch
        self._detect_batch = detector

    @staticmethod
    def available() -> bool:
        try:
            import nudenet  # noqa: F401
            return True
        except Exception:
            return False

    def __call__(self, image: Image.Image) -> NSFWResult:
        t0 = time.perf_counter()
        img = image.convert("RGB")
        if max(img.size) > self.max_side:
            s = self.max_side / max(img.size)
            img = img.resize((round(img.width * s), round(img.height * s)), Image.BILINEAR)
        w, h = img.size
        bgr = np.ascontiguousarray(np.asarray(img)[:, :, ::-1])
        boxes = [(0, 0, w, h)] + (tile_boxes(w, h, *self.grid) if self.grid else [])
        crops = [np.ascontiguousarray(bgr[y0:y1, x0:x1]) for x0, y0, x1, y1 in boxes]
        dets = self._detect_batch(crops, batch_size=len(crops))
        regions: List[NSFWRegion] = []
        for (x0, y0, _, _), det in zip(boxes, dets):
            for d in det:
                cls = d["class"]
                if cls not in REGION_MAP or d["score"] < self.min_score:
                    continue
                bx, by, bw, bh = d["box"]
                regions.append(NSFWRegion(cls, REGION_MAP[cls][0], float(d["score"]),
                                          ((x0 + bx) / w, (y0 + by) / h, (x0 + bx + bw) / w, (y0 + by + bh) / h)))
        regions = _nms(regions)
        return NSFWResult(regions_to_probs(regions), regions, (time.perf_counter() - t0) * 1000, self.name)


def load_nsfw_expert(kind: str = "auto") -> Optional[NudeNetExpert]:
    """``auto`` returns the NudeNet expert when the package is installed, otherwise ``None``."""
    if kind in ("none", "off", ""):
        return None
    if kind in ("auto", "nudenet"):
        if NudeNetExpert.available():
            try:
                expert = NudeNetExpert()
                expert(Image.new("RGB", (64, 64), "white"))  # fail now, not on the first frame
                return expert
            except Exception as exc:  # a broken install (model file, OpenCV) must not stop the rest of ScreenGuard
                if kind == "nudenet":
                    raise
                print(f"[screenguard] NudeNet is installed but failed to start ({exc.__class__.__name__}: {exc}); "
                      "NSFW detection is off")
                return None
        if kind == "nudenet":
            raise ImportError("NudeNet is not installed: pip install nudenet")
    return None
