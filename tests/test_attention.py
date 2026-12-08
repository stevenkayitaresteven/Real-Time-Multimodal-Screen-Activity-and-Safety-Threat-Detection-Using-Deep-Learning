"""The fusion-attention read-out re-runs the model faithfully and returns well-formed attention."""
import numpy as np
import pytest
import torch
from PIL import Image, ImageDraw

from screenguard.config import ModelConfig
from screenguard.data.preprocess import preprocess
from screenguard.explain.attention import fusion_attention, top_pieces
from screenguard.models.multitask import build_model
from screenguard.taxonomy import TASKS
from screenguard.text.tokenizer import ByteTokenizer


def screen():
    img = Image.new("RGB", (640, 360), "white")
    ImageDraw.Draw(img).rectangle([40, 40, 400, 120], fill="#3355ff")
    return img


@pytest.fixture(scope="module")
def model():
    torch.manual_seed(0)
    cfg = ModelConfig(vision="tiny_cnn", dim=64, text_depth=1, text_heads=2, fusion="attention", fusion_depth=2,
                      fusion_heads=4, text_downsample=8, text_stem="ngram")
    return build_model(cfg, TASKS, img_size=(144, 256), max_text_len=256).eval()


def test_logits_match_the_model(model):
    text = "Your password expires today.\nSign in at aurora-mail-security.com/renew"
    r = fusion_attention(model, screen(), text, (144, 256), 256)
    x = torch.from_numpy(preprocess(screen(), (144, 256)))[None]
    ids = torch.from_numpy(ByteTokenizer(256).encode(text))[None]
    with torch.no_grad():
        ref = model(x, ids)
    for t in model.task_names:
        assert np.allclose(r["tasks"][t]["logits"], ref[t][0].numpy(), atol=1e-4)


def test_attention_shapes_and_pieces(model):
    text = "hello there, open invoice.pdf.exe now"
    r = fusion_attention(model, screen(), text, (144, 256), 256, temperatures={"threat": 2.0})
    rows, cols = r["grid"]
    assert (rows, cols) == (5, 8)
    assert r["n_text_tokens"] == 256 // 8 and r["has_text"]
    assert "".join(r["pieces"]).startswith(text[:7])  # first piece is the CLS slot plus 7 bytes
    assert "".join(r["pieces"]) == text
    for t, a in r["tasks"].items():
        assert len(a["visual"]) == rows * cols and len(a["text"]) == len(r["pieces"])
        assert 0 <= a["share_text"] <= 1 and abs(sum(a["probs"]) - 1) < 1e-6
        assert min(a["visual"] + a["text"]) >= 0
    assert top_pieces(r["pieces"], r["tasks"]["threat"]["text"], 3)


def test_no_text_means_no_text_attention(model):
    r = fusion_attention(model, screen(), "", (144, 256), 256)
    assert not r["has_text"] and r["pieces"] == []
    for a in r["tasks"].values():
        assert a["text"] == [] and a["share_text"] == 0
        assert sum(a["visual"]) > 0  # all attention goes to the screen tiles and the task tokens


def test_onnx_readout_matches_pytorch(model, tmp_path):
    """The exported read-out (used by the demo without PyTorch) returns what the PyTorch path returns."""
    pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    from screenguard.explain.attention import OnnxAttention, export_attention_onnx

    path = tmp_path / "m.attn.onnx"
    rep = export_attention_onnx(model, (144, 256), 256, str(path))
    assert rep["grid"] == [5, 8] and rep["max_abs_diff"] < 1e-4
    onnx_ro = OnnxAttention(str(path))
    for text in ("Reset your password at aurora-mail-security.com/renew", ""):
        a = fusion_attention(model, screen(), text, (144, 256), 256, temperatures={"threat": 2.0})
        b = onnx_ro(screen(), text, temperatures={"threat": 2.0})
        assert a["pieces"] == b["pieces"] and a["grid"] == b["grid"] and a["has_text"] == b["has_text"]
        for t in model.task_names:
            for k in ("visual", "text", "logits", "probs"):
                assert np.allclose(a["tasks"][t][k], b["tasks"][t][k], atol=1e-4), (t, k)
