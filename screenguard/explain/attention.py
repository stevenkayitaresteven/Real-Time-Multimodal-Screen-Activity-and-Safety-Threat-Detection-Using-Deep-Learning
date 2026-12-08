"""Where each task looked: the attention of the fusion Transformer's task tokens.

ScreenThreatNet's attention fusion runs one Transformer over ``[task tokens | visual tokens | text tokens]``.
Each task (activity, NSFW, threat) owns a query token, and its output after the last layer is what that task's head
classifies. This module re-runs the network step by step with the trained weights and reads out, for every task
token, its attention weights in the last fusion layer (averaged over heads):

* over the visual tokens: one weight per cell of the vision encoder's feature map (5 x 8 = 40 for a 144 x 256
  input to TinyCNN), i.e. a tile of the screen;
* over the text tokens: one weight per pooled byte window (8 bytes each, up to 128 tokens for 1024 bytes).

The forward pass is the model's own, layer by layer, so the returned logits equal ``model(image, ids)``
(checked in ``tests/test_attention.py``). The same computation is exported once to ONNX
(``<model>.attn.onnx``, see :func:`export_attention_onnx`), so the demo can show it with ONNX Runtime alone, without
PyTorch; :class:`OnnxAttention` reads that file and returns exactly what :func:`fusion_attention` returns. Attention shows what a task token mixed into its representation in that
layer; it is not a full causal explanation (see the occlusion and Grad-CAM explainers for that).
"""
from __future__ import annotations

import json
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from ..data.preprocess import preprocess
from ..text.tokenizer import BYTE_OFFSET, CLS_ID, SEP_ID, ByteTokenizer

META_KEY = "screenguard_attention"  # ONNX metadata entry of an exported read-out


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


def readout_module(model):
    """A ``torch.nn.Module`` that runs ``model`` layer by layer and also returns the last fusion layer's attention.

    ``forward(image [B,3,H,W], text_ids [B,L])`` returns ``(*logits per task, attention [B, n_task, S], text_valid
    [B, T], has_text [B])`` where ``S = n_task + n_visual + T`` and ``attention`` holds the task-token rows of the
    last layer's attention, averaged over heads. After a forward pass, ``.grid`` is the visual token grid."""
    import torch
    from torch import nn

    class AttentionReadout(nn.Module):
        def __init__(self, m):
            super().__init__()
            if not hasattr(m.fusion, "task_tokens"):
                raise ValueError("fusion attention needs the attention fusion (model.fusion = AttentionFusion)")
            self.model = m
            self.grid = (0, 0)

        def forward(self, image, text_ids):
            m, fusion = self.model, self.model.fusion
            b = (image if m.use_image else text_ids).shape[0]
            n_task = fusion.num_tasks
            seq = [fusion.task_tokens.expand(b, -1, -1) + fusion.type_embed[0]]
            masks = [torch.zeros(b, n_task, dtype=torch.bool)]
            if m.use_image:
                v_tokens, grid = m.vision(image)
                self.grid = (int(grid[0]), int(grid[1]))
                seq.append(v_tokens + fusion.type_embed[1])
                masks.append(torch.zeros(b, v_tokens.shape[1], dtype=torch.bool))
            t_valid = torch.zeros(b, 0, dtype=torch.bool)
            has_text = torch.zeros(b, dtype=torch.bool)
            if m.use_text:
                t_tokens, t_valid, has_text = m.text(text_ids)
                seq.append(t_tokens + fusion.type_embed[2])
                masks.append(~t_valid | ~has_text.unsqueeze(1))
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
            logits = tuple(m.heads[t](feats[:, i]) for i, t in enumerate(m.task_names))
            return logits + (attn[:, :n_task], t_valid, has_text)

    return AttentionReadout(model).eval()


def summarise(attention: np.ndarray, logits: Dict[str, np.ndarray], ids: np.ndarray, text_valid: np.ndarray,
              has_text: bool, grid: Sequence[int], downsample: int, task_names: Sequence[str],
              temperatures: Optional[Dict[str, float]] = None) -> Dict:
    """Turn the raw read-out of one frame into per-task weights over screen tiles and text pieces.

    ``attention`` is ``[n_task, S]`` (task-token rows of the last layer), ``logits`` maps each task to ``[C]``,
    ``ids`` is the encoded text ``[L]`` and ``text_valid`` is ``[T]``. Shared by the PyTorch and ONNX paths."""
    w = np.asarray(attention, dtype=np.float64)
    n_task = len(task_names)
    valid = np.asarray(text_valid, dtype=bool) & bool(has_text)
    n_vis = w.shape[1] - n_task - len(valid)
    k = int(downsample)
    pieces = [_piece(ids[j * k:(j + 1) * k]) for j in np.flatnonzero(valid)]
    temps = temperatures or {}
    tasks = {}
    for i, t in enumerate(task_names):
        vis = w[i, n_task:n_task + n_vis]
        txt = w[i, n_task + n_vis:][valid]
        tot = float(vis.sum() + txt.sum()) or 1.0
        z = np.asarray(logits[t], dtype=np.float64) / temps.get(t, 1.0)
        p = np.exp(z - z.max())
        tasks[t] = {"visual": vis.tolist(), "text": txt.tolist(), "share_text": float(txt.sum()) / tot,
                    "logits": np.asarray(logits[t]).tolist(), "probs": (p / p.sum()).tolist()}
    return {"grid": [int(grid[0]), int(grid[1])], "pieces": pieces, "n_text_tokens": int(len(valid)),
            "has_text": bool(has_text), "tasks": tasks, "task_names": list(task_names)}


def fusion_attention(model, image: Image.Image, text: str, img_size: Tuple[int, int], max_text_len: int,
                     temperatures: Optional[Dict[str, float]] = None) -> Dict:
    """Run ``model`` (PyTorch) on one frame and return per-task attention over visual and text tokens.

    Returns ``grid`` (rows, cols of visual tokens), ``pieces`` (the text of each valid text token), and per task:
    ``visual`` (``rows*cols`` weights), ``text`` (one weight per valid text token), ``share_text`` (the share of
    the task token's attention on text vs. visual tokens, ignoring the task tokens), and ``probs``.
    """
    import torch

    model.eval()
    x = torch.from_numpy(preprocess(image, tuple(img_size)))[None]
    ids_np = ByteTokenizer(max_text_len).encode(text or "")
    ro = readout_module(model)
    with torch.no_grad():
        out = ro(x, torch.from_numpy(ids_np)[None])
    n = len(model.task_names)
    logits = {t: out[i][0].numpy() for i, t in enumerate(model.task_names)}
    k = model.text.downsample if model.use_text else 8
    return summarise(out[n][0].numpy(), logits, ids_np, out[n + 1][0].numpy(), bool(out[n + 2][0]), ro.grid, k,
                     model.task_names, temperatures)


class OnnxAttention:
    """The exported read-out (``<model>.attn.onnx``) run with ONNX Runtime: :func:`fusion_attention` without PyTorch."""

    def __init__(self, path: str, threads: Optional[int] = None):
        import onnxruntime as ort

        opts = ort.SessionOptions()
        if threads:
            opts.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        meta = self.sess.get_modelmeta().custom_metadata_map
        if META_KEY not in meta:
            raise ValueError(f"{path} is not an exported attention read-out (no {META_KEY!r} metadata)")
        self.meta = json.loads(meta[META_KEY])
        self.input_names = [i.name for i in self.sess.get_inputs()]
        self.tok = ByteTokenizer(int(self.meta["max_text_len"]))

    def __call__(self, image: Image.Image, text: str, temperatures: Optional[Dict[str, float]] = None) -> Dict:
        m = self.meta
        ids = self.tok.encode(text or "")
        x = preprocess(image, tuple(m["img_size"]))[None].astype(np.float32)
        feeds = {n: (x if n == "image" else ids[None].astype(np.int64)) for n in self.input_names}
        out = self.sess.run(None, feeds)
        names = m["task_names"]
        n = len(names)
        logits = {t: out[i][0] for i, t in enumerate(names)}
        return summarise(out[n][0], logits, ids, out[n + 1][0], bool(out[n + 2][0]), m["grid"], m["downsample"], names,
                         temperatures)


def export_attention_onnx(model, img_size: Tuple[int, int], max_text_len: int, out_path: str, opset: int = 17) -> Dict:
    """Export the read-out of ``model`` (PyTorch, attention fusion) to ONNX and check it against PyTorch.

    The file is self-describing: grid, text downsampling, task names and input sizes are stored in its metadata."""
    import warnings

    import onnx
    import torch

    ro = readout_module(model)
    h, w = img_size
    g = torch.Generator().manual_seed(0)
    img = torch.randn(1, 3, h, w, generator=g)
    ids = torch.from_numpy(ByteTokenizer(max_text_len).encode("Verify your account at aurora-mail.com\nreply"))[None]
    with torch.no_grad():
        ref = [t.numpy() for t in ro(img, ids)]
    names = [f"{t}_logits" for t in model.task_names] + ["attention", "text_valid", "has_text"]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        torch.onnx.export(ro, (img, ids), str(out_path), input_names=["image", "text_ids"], output_names=names,
                          dynamic_axes={"image": {0: "batch"}, "text_ids": {0: "batch"}, **{n: {0: "batch"} for n in names}},
                          opset_version=opset, dynamo=False)
    proto = onnx.load(str(out_path))
    meta = {"grid": list(ro.grid), "downsample": int(model.text.downsample if model.use_text else 8),
            "task_names": list(model.task_names), "img_size": [int(h), int(w)], "max_text_len": int(max_text_len),
            "layer": "last fusion layer", "heads": "averaged"}
    entry = proto.metadata_props.add()
    entry.key, entry.value = META_KEY, json.dumps(meta)
    onnx.save(proto, str(out_path))
    import onnxruntime as ort

    got = ort.InferenceSession(str(out_path), providers=["CPUExecutionProvider"]).run(
        None, {"image": img.numpy(), "text_ids": ids.numpy()})
    diff = max(float(np.abs(a.astype(np.float64) - b.astype(np.float64)).max()) for a, b in zip(ref, got) if a.size)
    return {"attention_onnx": str(out_path), "max_abs_diff": round(diff, 7), **meta}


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
