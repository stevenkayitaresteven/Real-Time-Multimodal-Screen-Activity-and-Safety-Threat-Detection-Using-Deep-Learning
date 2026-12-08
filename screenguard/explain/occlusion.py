"""Which on-screen text (and which screen tiles) made the network decide? Model-only attribution by occlusion.

The explanation has two stages, and each stage is one batched forward pass of the deployed network (ONNX or
PyTorch, no gradients). The rules play no part in it.

1. **Where.** Slide a window of ``window`` consecutive OCR lines over the screen text. Feed each window *alone*
   (with the same image) and keep the one with the highest log-odds for the target class. This is the passage that,
   on its own, is most sufficient for the decision, such as the phishing message among the chat list, the window
   title and the menu bar.
2. **Which words.** Blank out each word of that passage, replacing it with spaces so byte positions do not shift.
   A word's weight is how much the target log-odds fall without it.

Log-odds are used instead of probabilities because a confident network saturates near 1.0. Removing one of
several cues then barely changes the probability, but it still lowers the log-odds. On screen, the same message
often appears twice (as a list preview and in full), so occluding words in the full screen text underestimates them.
The window stage avoids this.

Cost for the demo model: about 7 ms per variant on one CPU core, so typically 50–80 variants and 0.3–0.6 s.
"""
from __future__ import annotations

import re
from typing import Callable, Dict, List, Optional

import numpy as np

_WORD = re.compile(r"\S+")
_HAS_ALNUM = re.compile(r"[0-9A-Za-z]")


def log_odds(z: np.ndarray, target: int) -> np.ndarray:
    """``log p(target) - log(1 - p(target))`` from logits ``[B, C]``, computed without saturating."""
    z = np.asarray(z, dtype=np.float64)
    others = np.delete(z, target, axis=-1)
    m = others.max(axis=-1, keepdims=True)
    return z[:, target] - (m[:, 0] + np.log(np.exp(others - m).sum(axis=-1)))


def _softmax(z: np.ndarray) -> np.ndarray:
    e = np.exp(z - z.max(-1, keepdims=True))
    return e / e.sum(-1, keepdims=True)


def text_occlusion(logits_fn: Callable[[np.ndarray, np.ndarray], np.ndarray], image: np.ndarray, text: str,
                   encode: Callable[[str], np.ndarray], target: Optional[int] = None, window: int = 3,
                   max_windows: int = 64, max_words: int = 40, top_k: int = 6) -> Dict:
    """Explain one prediction of one task.

    Args:
        logits_fn: maps a batch ``(images [B,3,H,W], ids [B,L])`` to (temperature-scaled) logits ``[B, C]`` of the task.
        image: one preprocessed image ``[3,H,W]`` (the same for every variant).
        text: the OCR text the network read.
        encode: tokenizer ``str -> ids [L]``.
        target: class index to explain; defaults to the network's top class on the full input.

    Returns a dict with ``target``, ``p`` (the target probability on the full input), ``passage`` (the window of
    lines most sufficient for the target), ``p_passage`` (the target probability with only that passage as text),
    ``words`` (``[(word, weight)]``, strongest first; a weight is the fall in log-odds without the word) and
    ``variants`` (the number of forward passes used).
    """
    z0 = np.asarray(logits_fn(image[None], encode(text)[None]), dtype=np.float64)
    p0 = _softmax(z0[0])
    if target is None:
        target = int(np.argmax(p0))
    out: Dict = {"target": target, "p": float(p0[target]), "passage": "", "p_passage": None, "words": [], "variants": 1}
    # lines with a few letters or digits: OCR crumbs of icons ("p", "@") make passages harder to read
    lines = [ln.strip() for ln in text.split("\n") if len(_HAS_ALNUM.findall(ln)) >= 3]
    if not lines:
        return out

    def run(variants: List[str]) -> np.ndarray:
        ids = np.stack([encode(v) for v in variants])
        out["variants"] += len(variants)
        return np.asarray(logits_fn(np.repeat(image[None], len(variants), axis=0), ids), dtype=np.float64)

    windows = ["\n".join(lines[i:i + window]) for i in range(max(1, len(lines) - window + 1))][:max_windows]
    zw = run(windows)
    s = log_odds(zw, target)
    best = int(np.argmax(s))
    passage = windows[best]
    out["passage"] = passage
    out["p_passage"] = float(_softmax(zw[best])[target])

    spans = [m.span() for m in _WORD.finditer(passage) if _HAS_ALNUM.search(m.group())][:max_words]
    if spans:
        d = s[best] - log_odds(run([passage[:a] + " " * (b - a) + passage[b:] for a, b in spans]), target)
        order = np.argsort(-d)
        out["words"] = [(passage[spans[i][0]:spans[i][1]], round(float(d[i]), 3)) for i in order[:top_k] if d[i] > 0.05]
    return out


def visual_occlusion(logits_fn: Callable[[np.ndarray, np.ndarray], np.ndarray], image: np.ndarray, ids: np.ndarray,
                     grid=(5, 8), target: Optional[int] = None, batch: int = 20) -> Dict:
    """Which parts of the screen made the network decide? Hide one tile at a time and measure the fall.

    The model input is cut into ``grid`` tiles (by default the vision encoder's own 5 x 8 token grid). Each variant
    replaces one tile with the dataset mean (zero after normalisation) and keeps the text, so the map shows what
    the *image* contributed. A tile's score is how much the target probability falls without it (never negative).
    Forward passes only, so it runs with ONNX Runtime: 1 + rows x cols passes (41 for the demo model, about 0.3 s).

    Args:
        logits_fn: maps ``(images [B,3,H,W], ids [B,L])`` to (temperature-scaled) logits ``[B, C]`` of one task.
        image: one preprocessed image ``[3,H,W]``; ids: its encoded text ``[L]``.

    Returns ``target``, ``p`` (target probability on the full input), ``drop`` (``[rows, cols]``) and ``variants``.
    """
    rows, cols = int(grid[0]), int(grid[1])
    _, h, w = image.shape
    p0 = _softmax(np.asarray(logits_fn(image[None], ids[None]), dtype=np.float64)[0])
    if target is None:
        target = int(np.argmax(p0))
    ys = np.linspace(0, h, rows + 1).round().astype(int)
    xs = np.linspace(0, w, cols + 1).round().astype(int)
    tiles = [(ys[r], ys[r + 1], xs[c], xs[c + 1]) for r in range(rows) for c in range(cols)]
    probs = []
    for i in range(0, len(tiles), batch):
        chunk = tiles[i:i + batch]
        x = np.repeat(image[None], len(chunk), axis=0)
        for j, (y0, y1, x0, x1) in enumerate(chunk):
            x[j, :, y0:y1, x0:x1] = 0.0
        z = np.asarray(logits_fn(x, np.repeat(ids[None], len(chunk), axis=0)), dtype=np.float64)
        probs.append(_softmax(z)[:, target])
    drop = np.clip(p0[target] - np.concatenate(probs), 0, None).reshape(rows, cols)
    return {"target": target, "p": float(p0[target]), "drop": drop, "variants": 1 + len(tiles)}
