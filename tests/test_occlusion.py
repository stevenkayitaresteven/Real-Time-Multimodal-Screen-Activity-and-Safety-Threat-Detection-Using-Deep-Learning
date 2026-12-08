"""Model-only text attribution by occlusion (screenguard/explain/occlusion.py)."""
import numpy as np

from screenguard.explain.occlusion import log_odds, text_occlusion


def toy_logits(images, ids):
    """A stand-in 'network': class 1 fires on the bytes of 'verify', class 2 on 'prize'."""
    out = []
    for row in ids:
        s = bytes(int(i) - 4 for i in row if i >= 4).decode("latin-1")
        out.append([1.0, 4.0 * s.count("verify") + 0.5 * s.count("now"), 3.0 * s.count("prize")])
    return np.asarray(out)


def encode(text, n=256):
    b = [c + 4 for c in text.encode()[: n - 1]]
    return np.asarray([1] + b + [0] * (n - 1 - len(b)), dtype=np.int64)


def test_log_odds_matches_softmax():
    z = np.array([[0.2, 3.0, -1.0], [5.0, -2.0, 0.0]])
    p = np.exp(z) / np.exp(z).sum(1, keepdims=True)
    assert np.allclose(log_odds(z, 1), np.log(p[:, 1] / (1 - p[:, 1])))


def test_occlusion_finds_passage_and_words():
    text = "Inbox\nMom: dinner at 7?\nBank: please verify your account now\nat secure-login.example\nTrash"
    r = text_occlusion(toy_logits, np.zeros((3, 4, 4), np.float32), text, encode, window=2)
    assert r["target"] == 1 and r["p"] > 0.9
    assert "verify" in r["passage"] and r["p_passage"] > 0.9
    assert r["words"][0][0] == "verify" and r["words"][0][1] > 1.0
    assert all(w != "Mom:" for w, _ in r["words"])
    assert r["variants"] > 1


def test_occlusion_without_text():
    r = text_occlusion(toy_logits, np.zeros((3, 4, 4), np.float32), "  \n ", encode)
    assert r["passage"] == "" and r["words"] == [] and r["variants"] == 1


def test_visual_occlusion_finds_the_tile():
    """Class 1 depends on the bright top-left tile only; hiding that tile is the only thing that lowers it."""
    from screenguard.explain.occlusion import visual_occlusion

    def logits(images, ids):
        s = images[:, :, :10, :10].mean(axis=(1, 2, 3))
        return np.stack([np.zeros_like(s), 4 * s], axis=1)

    x = np.zeros((3, 50, 80), np.float32)
    x[:, :10, :10] = 1.0
    r = visual_occlusion(logits, x, np.zeros(16, np.int64), grid=(5, 8))
    assert r["target"] == 1 and r["variants"] == 41 and r["drop"].shape == (5, 8)
    assert r["drop"][0, 0] > 0.4 and r["drop"].sum() == r["drop"][0, 0]
