"""Random Live Lab scenes used to adapt the model to the virtual desktop: labels and layout invariants."""
import importlib.util
import json
import random
import sys
from pathlib import Path

from screenguard.taxonomy import TASKS, THREAT_COMPATIBILITY

ROOT = Path(__file__).resolve().parents[1]


def load_scenes():
    spec = importlib.util.spec_from_file_location("demo_scenes", ROOT / "demo" / "tools" / "scenes.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["demo_scenes"] = mod
    spec.loader.exec_module(mod)
    return mod


scenes = load_scenes()


def test_every_activity_has_an_app():
    assert set(scenes.APP_OF) == set(TASKS["activity"])
    assert set(scenes.BUILDERS) == set(scenes.ACTIVITY_OF)


def test_builders_cover_every_compatible_threat():
    rng = random.Random(0)
    for activity, priors in THREAT_COMPATIBILITY.items():
        for threat in priors:
            spec, label = scenes.random_scene(rng, activity, threat)
            assert label == {**label, "activity": activity, "threat": threat}
            json.dumps(spec)  # must be serialisable to send to the page


def test_random_scenes_are_consistent():
    rng = random.Random(1)
    for _ in range(300):
        spec, label = scenes.random_scene(rng)
        assert label["threat"] in THREAT_COMPATIBILITY[label["activity"]]
        apps = [a["id"] for a in spec["apps"]]
        assert apps[-1] == spec["focus"] == label["app"] == scenes.APP_OF[label["activity"]]  # focused window on top
        assert len(set(apps)) == len(apps) and len(apps) <= 4
        assert apps[:-1] == label["background"]
        for a in spec["apps"]:
            g = a["geom"]
            assert 0 <= g["x"] and g["x"] + g["w"] <= 1.001 and 0 <= g["y"] and g["y"] + g["h"] <= 1.001
