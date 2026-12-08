"""Where each task looked: the attention of the fusion Transformer's task tokens.

ScreenThreatNet's attention fusion runs one Transformer over ``[task tokens | visual tokens | text tokens]``.
Each task (activity, NSFW, threat) owns a query token, and its output after the last layer is what that task's head
classifies. This module re-runs the network step by step with the trained weights and reads out, for every task
token, its attention weights in the last fusion layer (averaged over heads):

* over the visual tokens: one weight per cell of the vision encoder's feature map (5 x 8 = 40 for a 144 x 256
  input to TinyCNN), i.e. a tile of the screen;
* over the text tokens: one weight per pooled byte window (8 bytes each, up to 128 tokens for 1024 bytes).

The forward pass is the model's own, layer by layer, so the returned logits equal ``model(image, ids)``
(checked in ``tests/test_attention.py``). Attention shows what a task token mixed into its representation in that
layer; it is not a full causal explanation (see the occlusion and Grad-CAM explainers for that).
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
from PIL import Image

from ..data.preprocess import preprocess
from ..text.tokenizer import BYTE_OFFSET, CLS_ID, SEP_ID, ByteTokenizer


def _piece(ids: np.ndarray) -> str:
    """The text an 8-byte window covers, as a person would read it (``↵`` for a line break)."""
    out = bytearray()
    for i in ids:
        if i >= BYTE_OFFSET:
            out.append(int(i) - BYTE_OFFSET)
        elif i == SEP_ID:
            out.extend("↵".encode())
        elif i != CLS_ID:
            break  # padding
    return out.decode("utf-8", errors="replace")


@torch.no_grad()
def fusion_attention(model, image: Image.Image, text: str, img_size: Tuple[int, int], max_text_len: int,
                     temperatures: Optional[Dict[str, float]] = None) -> Dict:
    """Run ``model`` on one frame and return per-task attention over visual and text tokens.

    Returns ``grid`` (rows, cols of visual tokens), ``pieces`` (the text of each valid text token), and per task:
    ``visual`` (``rows*cols`` weights), ``text`` (one weight per valid text token), ``share_text`` (the share of
    the task token's attention on text vs. visual tokens, ignoring the task tokens), and ``probs``.
    """
    fusion = model.fusion
    if not hasattr(fusion, "task_tokens"):
        raise ValueError("fusion attention needs the attention fusion (model.fusion = AttentionFusion)")
    model.eval()
    x = torch.from_numpy(preprocess(image, tuple(img_size)))[None]
    ids_np = ByteTokenizer(max_text_len).encode(text or "")
    ids = torch.from_numpy(ids_np)[None]
    n_task = fusion.num_tasks

    seq, masks = [fusion.task_tokens + fusion.type_embed[0]], [torch.zeros(1, n_task, dtype=torch.bool)]
    grid, n_vis = (0, 0), 0
    if model.use_image:
        v_tokens, grid = model.vision(x)
        n_vis = v_tokens.shape[1]
        seq.append(v_tokens + fusion.type_embed[1])
        masks.append(torch.zeros(1, n_vis, dtype=torch.bool))
    t_valid = torch.zeros(1, 0, dtype=torch.bool)
    has_text = False
    if model.use_text:
        t_tokens, t_valid, has_text_t = model.text(ids)
        has_text = bool(has_text_t[0])
        seq.append(t_tokens + fusion.type_embed[2])
        masks.append(~t_valid | ~has_text_t.unsqueeze(1))
    h, mask = torch.cat(seq, 1), torch.cat(masks, 1)

    attn = None
    for layer in fusion.encoder.layers:  # norm_first TransformerEncoderLayer, written out to keep the weights
        y = layer.norm1(h)
        a, attn = layer.self_attn(y, y, y, key_padding_mask=mask, need_weights=True, average_attn_weights=True)
        h = h + layer.dropout1(a)
        h = h + layer.dropout2(layer.linear2(layer.dropout(layer.activation(layer.linear1(layer.norm2(h))))))
    if fusion.encoder.norm is not None:
        h = fusion.encoder.norm(h)
    feats = fusion.norm(h[:, :n_task])
    logits = {t: model.heads[t](feats[:, i])[0] for i, t in enumerate(model.task_names)}

    w = attn[0].numpy()  # [S, S], rows = queries
    valid = t_valid[0].numpy() & has_text if model.use_text else np.zeros(0, bool)
    k = model.text.downsample if model.use_text else 8
    pieces = [_piece(ids_np[j * k:(j + 1) * k]) for j in np.flatnonzero(valid)]
    temps = temperatures or {}
    tasks = {}
    for i, t in enumerate(model.task_names):
        vis = w[i, n_task:n_task + n_vis]
        txt = w[i, n_task + n_vis:][valid] if model.use_text else np.zeros(0)
        tot = float(vis.sum() + txt.sum()) or 1.0
        z = logits[t].numpy() / temps.get(t, 1.0)
        p = np.exp(z - z.max())
        tasks[t] = {"visual": vis.tolist(), "text": txt.tolist(), "share_text": float(txt.sum()) / tot,
                    "logits": logits[t].numpy().tolist(), "probs": (p / p.sum()).tolist()}
    return {"grid": [int(grid[0]), int(grid[1])], "pieces": pieces, "n_text_tokens": int(t_valid.shape[1]),
            "has_text": has_text, "tasks": tasks, "task_names": list(model.task_names)}


def top_pieces(pieces: List[str], weights: List[float], k: int = 6) -> List[Tuple[str, float]]:
    """The ``k`` most attended text pieces, strongest first, with blank pieces skipped."""
    order = np.argsort(-np.asarray(weights)) if weights else []
    out = []
    for j in order:
        if pieces[j].strip(" ↵"):
            out.append((pieces[j], float(weights[j])))
        if len(out) == k:
            break
    return out
