"""Write a synthetic dataset split to disk (JPEG images + JSONL manifest)."""
from __future__ import annotations

import json
import os
from collections import Counter
from multiprocessing import get_context
from pathlib import Path
from typing import Dict, Optional, Tuple

from .synthetic import ScreenGenerator

_GEN: Optional[ScreenGenerator] = None
_OUT: Optional[Path] = None
_QUALITY = 90


def _init(width: int, height: int, mobile_p: float, seed: int, out: str, quality: int) -> None:
    global _GEN, _OUT, _QUALITY
    _GEN = ScreenGenerator(width, height, mobile_p, seed)
    _OUT = Path(out)
    _QUALITY = quality


def _render(i: int) -> Dict:
    assert _GEN is not None and _OUT is not None
    s = _GEN.generate(i)
    rel = f"images/{i:06d}.jpg"
    s.image.save(_OUT / rel, quality=_QUALITY)
    return {"image": rel, "text": s.text, "url": s.url, "activity": s.activity, "threat": s.threat, "nsfw": None,
            "device": s.device, "width": s.image.width, "height": s.image.height, **s.meta}


def generate_split(out_dir: str, n: int, seed: int, width: int = 640, height: int = 360, mobile_p: float = 0.2,
                   workers: int = 0, quality: int = 90) -> Tuple[str, Counter]:
    out = Path(out_dir)
    (out / "images").mkdir(parents=True, exist_ok=True)
    workers = workers or max(1, (os.cpu_count() or 2))
    args = (width, height, mobile_p, seed, str(out), quality)
    if workers == 1:
        _init(*args)
        records = [_render(i) for i in range(n)]
    else:
        with get_context("spawn" if os.name == "nt" else "fork").Pool(workers, initializer=_init, initargs=args) as pool:
            records = list(pool.imap(_render, range(n), chunksize=32))
    manifest = out / "manifest.jsonl"
    with open(manifest, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    counts = Counter((r["activity"], r["threat"]) for r in records)
    return str(manifest), counts
