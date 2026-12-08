"""Explanations for a single prediction.

* **Grad-CAM** (Selvaraju et al., 2017) on the visual tokens: works for every
  backbone because all encoders expose a token grid.
* **Gradient x input** saliency on byte embeddings, aggregated to words: shows
  which words / URL fragments drove the decision.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
from PIL import Image

from ..data.preprocess import preprocess
from ..text.tokenizer import BYTE_OFFSET, SEP_ID, ByteTokenizer
from .heatmap import jet, letterbox_geometry, overlay


_jet, _letterbox_geometry = jet, letterbox_geometry  # kept for older imports


def word_saliency(ids: np.ndarray, scores: np.ndarray, top_k: int = 10) -> List[Tuple[str, float]]:
    words: Dict[str, float] = {}
    cur, cur_s = bytearray(), 0.0

    def flush():
        nonlocal cur, cur_s
        if cur:
            w = cur.decode("utf-8", errors="replace").strip(".,;:!?()[]{}\"'")
            if len(w) > 1:
                words[w] = max(words.get(w, 0.0), cur_s)
        cur, cur_s = bytearray(), 0.0

    for i, s in zip(ids, scores):
        i = int(i)
        if i == SEP_ID or i < BYTE_OFFSET or (i - BYTE_OFFSET) in (32, 9):
            flush()
            continue
        cur.append(i - BYTE_OFFSET)
        cur_s += float(s)
    flush()
    total = sum(words.values()) or 1.0
    return [(w, round(s / total, 4)) for w, s in sorted(words.items(), key=lambda kv: -kv[1])[:top_k]]


def explain(model, image: Image.Image, text: str, img_size: Tuple[int, int], max_text_len: int, task: str = "threat",
            target: Optional[int] = None, alpha: float = 0.45) -> Dict:
    model.eval()
    tok = ByteTokenizer(max_text_len)
    x = torch.from_numpy(preprocess(image, img_size))[None]
    ids_np = tok.encode(text)
    ids = torch.from_numpy(ids_np)[None]
    with torch.enable_grad():
        out = model(x if model.use_image else None, ids if model.use_text else None, return_features=True)
        vt, emb = out["_vision_tokens"], out["_text_embeddings"]
        if vt is not None:
            vt.retain_grad()
        if emb is not None:
            emb.retain_grad()
        logits = out[task][0]
        cls = int(logits.argmax()) if target is None else int(target)
        model.zero_grad(set_to_none=True)
        logits[cls].backward()
    result: Dict = {"task": task, "class_index": cls, "logit": float(logits[cls].detach())}
    if vt is not None and vt.grad is not None:
        a, g = vt[0].detach(), vt.grad[0]
        cam = torch.relu((a * g.mean(0)).sum(-1))
        gh, gw = out["_grid"]
        result["overlay"], result["heatmap"] = overlay(image, cam.reshape(gh, gw).numpy(), img_size, alpha)
    if emb is not None and emb.grad is not None:
        sal = (emb.grad[0] * emb[0].detach()).sum(-1).abs().numpy()
        result["top_words"] = word_saliency(ids_np, sal)
    return result
