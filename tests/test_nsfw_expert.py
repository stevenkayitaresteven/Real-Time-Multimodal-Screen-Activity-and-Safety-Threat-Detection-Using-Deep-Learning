"""NSFW expert: region -> class mapping, tiling and integration with the analyser (no real detector needed)."""
import numpy as np
import pytest
from PIL import Image

from screenguard.nsfw_expert import NSFW_CLASSES, NSFWRegion, NudeNetExpert, regions_to_probs, tile_boxes


def test_no_regions_is_safe():
    p = regions_to_probs([])
    assert p.tolist() == [1.0, 0.0, 0.0]


def test_explicit_region_dominates():
    p = regions_to_probs([NSFWRegion("FEMALE_GENITALIA_EXPOSED", "explicit", 0.9, (0, 0, 1, 1))])
    assert NSFW_CLASSES[int(np.argmax(p))] == "explicit"
    assert p.sum() == pytest.approx(1.0)


def test_suggestive_region_and_weights():
    weak = regions_to_probs([NSFWRegion("ARMPITS_EXPOSED", "suggestive", 0.9, (0, 0, 1, 1))])
    strong = regions_to_probs([NSFWRegion("FEMALE_BREAST_COVERED", "suggestive", 0.9, (0, 0, 1, 1))])
    assert NSFW_CLASSES[int(np.argmax(weak))] == "safe"          # armpits alone are not suggestive
    assert NSFW_CLASSES[int(np.argmax(strong))] == "suggestive"
    both = regions_to_probs([NSFWRegion("FEMALE_BREAST_COVERED", "suggestive", 0.6, (0, 0, 1, 1)),
                             NSFWRegion("BUTTOCKS_COVERED", "suggestive", 0.6, (0, 0, 1, 1))])
    assert both[1] > strong[1] - 0.2 and both.sum() == pytest.approx(1.0)  # noisy-OR accumulates evidence


def test_tiles_cover_frame_with_overlap():
    w, h = 1440, 900
    boxes = tile_boxes(w, h, 3, 2, overlap=0.15)
    assert len(boxes) == 6
    assert min(b[0] for b in boxes) == 0 and min(b[1] for b in boxes) == 0
    assert max(b[2] for b in boxes) == w and max(b[3] for b in boxes) == h
    assert boxes[1][0] < boxes[0][2]  # neighbouring tiles overlap


def fake_detector(hit_tile: int, cls: str, score: float):
    """Detector stub that reports one box in tile ``hit_tile`` (index 0 is the whole frame)."""
    calls = []

    def detect_batch(crops, batch_size=None):
        calls.append([c.shape for c in crops])
        out = []
        for i, c in enumerate(crops):
            h, w = c.shape[:2]
            out.append([{"class": cls, "score": score, "box": [w // 4, h // 4, w // 2, h // 2]}] if i == hit_tile else
                       [{"class": "FACE_FEMALE", "score": 0.9, "box": [0, 0, 10, 10]}])  # unmapped class is ignored
        return out

    return detect_batch, calls


def test_expert_maps_tile_boxes_to_frame_coordinates():
    det, calls = fake_detector(hit_tile=6, cls="FEMALE_BREAST_EXPOSED", score=0.88)  # last tile = bottom-right
    expert = NudeNetExpert(grid=(3, 2), detector=det)
    res = expert(Image.new("RGB", (1200, 800), "white"))
    assert len(calls[0]) == 7  # full frame + 6 tiles in one batch
    assert res.label == "explicit"
    (r,) = res.regions
    x0, y0, x1, y1 = r.box
    assert 0.5 < x0 < x1 <= 1.0 and 0.4 < y0 < y1 <= 1.0  # bottom-right quadrant of the frame
    assert r.category == "explicit"


def test_expert_below_threshold_is_safe():
    det, _ = fake_detector(hit_tile=0, cls="BUTTOCKS_EXPOSED", score=0.2)
    res = NudeNetExpert(min_score=0.3, detector=det)(Image.new("RGB", (640, 360)))
    assert res.label == "safe" and not res.regions


def test_analyzer_uses_expert(tiny_checkpoint):
    from screenguard.realtime.backends import load_backend
    from screenguard.realtime.pipeline import ScreenAnalyzer

    det, _ = fake_detector(hit_tile=1, cls="FEMALE_BREAST_COVERED", score=0.95)
    analyzer = ScreenAnalyzer(load_backend(tiny_checkpoint), nsfw_expert=NudeNetExpert(detector=det))
    res = analyzer.analyze(Image.new("RGB", (640, 360), "gray"), text="holiday photos")
    assert res["nsfw"]["available"] and res["nsfw"]["source"] == "nudenet-320n"
    assert res["nsfw"]["label"] == "suggestive"
    assert res["nsfw"]["regions"][0]["category"] == "suggestive"
    assert "nsfw" in res["latency_ms"]


def test_analyzer_without_expert_reports_unavailable(tiny_checkpoint):
    from screenguard.realtime.backends import load_backend
    from screenguard.realtime.pipeline import ScreenAnalyzer

    res = ScreenAnalyzer(load_backend(tiny_checkpoint)).analyze(Image.new("RGB", (320, 180)), text="")
    assert res["nsfw"] == {"available": False}  # untrained NSFW head is never reported as a verdict
