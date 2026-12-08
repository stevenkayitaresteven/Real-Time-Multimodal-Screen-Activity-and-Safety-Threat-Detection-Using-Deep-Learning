"""Evaluate models on rendered Aurora desktop screens exactly as the Live Lab runs them.

    python demo/tools/evaluate_demo.py --model exports/screenguard_ocrft.onnx demo/models/screenguard_demo.onnx \
        --manifest data/demo/test_curated/manifest.jsonl data/demo/test_random/manifest.jsonl --out demo/models/eval.json

Each frame goes through a fresh :class:`ScreenAnalyzer` (the deployed pipeline, single frame, no temporal context)
with the frame's stored Tesseract text, so the numbers are what the panel shows the first time a screen appears.
Reported per model and test set:

* activity accuracy and macro-F1 (network);
* threat accuracy and macro-F1 for the network alone and for the deployed decision (network + rules + URL analysis);
* benign false-alarm rate and threat detection rate (any non-benign label counts as detected);
* for the curated set, results per hand-written scenario;
* for typed-message sets (``render_dataset.py --messages``), threat metrics per message set and app.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from screenguard.data.datasets import read_manifest  # noqa: E402
from screenguard.realtime.backends import load_backend  # noqa: E402
from screenguard.realtime.pipeline import ScreenAnalyzer  # noqa: E402
from screenguard.taxonomy import TASKS  # noqa: E402


def macro_f1(y, p, classes):
    f1s = []
    for c in classes:
        tp = sum(1 for a, b in zip(y, p) if a == c and b == c)
        fp = sum(1 for a, b in zip(y, p) if a != c and b == c)
        fn = sum(1 for a, b in zip(y, p) if a == c and b != c)
        if tp + fp + fn == 0:
            continue
        f1s.append(2 * tp / (2 * tp + fp + fn))
    return float(np.mean(f1s)) if f1s else 0.0


def evaluate(model_path: str, manifest: str, threads: int = 2) -> dict:
    backend = load_backend(model_path, threads=threads)
    recs = read_manifest(manifest)
    rows = []
    for r in recs:
        an = ScreenAnalyzer(backend)
        with Image.open(r["image"]) as im:
            res = an.analyze(im.convert("RGB"), text=r.get("ocr_text") or r.get("text") or "")
        mp = res["threat"]["model_probs"]
        rows.append({"activity": r["activity"], "threat": r["threat"], "scenario": r.get("scenario"), "capture": r.get("capture"),
                     "message_set": r.get("message_set"), "app": r.get("app"),
                     "pred_activity": res["activity"]["label"], "pred_threat": res["threat"]["label"],
                     "pred_threat_model": max(mp, key=mp.get)})
    acts, thrs = TASKS["activity"], TASKS["threat"]

    def threat_metrics(rs, key):
        y, p = [x["threat"] for x in rs], [x[key] for x in rs]
        ben = [b for a, b in zip(y, p) if a == "benign"]
        bad = [b for a, b in zip(y, p) if a != "benign"]
        return {"acc": float(np.mean([a == b for a, b in zip(y, p)])), "macro_f1": macro_f1(y, p, thrs),
                "false_alarm_rate": float(np.mean([b != "benign" for b in ben])) if ben else None,
                "detection_rate": float(np.mean([b != "benign" for b in bad])) if bad else None,
                "n_benign": len(ben), "n_threat": len(bad)}

    y_a, p_a = [x["activity"] for x in rows], [x["pred_activity"] for x in rows]
    y_t = [x["threat"] for x in rows]
    out = {"model": Path(model_path).name, "manifest": manifest, "n": len(rows),
           "activity_acc": float(np.mean([a == b for a, b in zip(y_a, p_a)])), "activity_macro_f1": macro_f1(y_a, p_a, acts)}
    for key, name in (("pred_threat_model", "network"), ("pred_threat", "deployed")):
        out[f"threat_{name}"] = threat_metrics(rows, key)
    if any(x["message_set"] for x in rows):
        groups = defaultdict(list)
        for x in rows:
            groups[f"{x['message_set']}/{x['app']}"].append(x)
            groups[f"{x['message_set']}/all"].append(x)
        out["per_message_group"] = {g: {"n": len(xs), "network": threat_metrics(xs, "pred_threat_model"),
                                        "deployed": threat_metrics(xs, "pred_threat")} for g, xs in sorted(groups.items())}
    conf = defaultdict(Counter)
    for x in rows:
        conf[x["activity"]][x["pred_activity"]] += 1
    out["activity_confusions"] = {k: dict(v) for k, v in conf.items() if len(v) > 1 or k not in v}
    by_cap = defaultdict(list)
    for x in rows:
        by_cap[x["capture"]].append(x["activity"] == x["pred_activity"] and x["threat"] == x["pred_threat"])
    out["both_correct_by_capture"] = {k: float(np.mean(v)) for k, v in by_cap.items()}
    if any(x["scenario"] for x in rows):
        per = defaultdict(list)
        for x in rows:
            per[x["scenario"]].append(x)
        out["per_scenario"] = {s: {"expected": f"{xs[0]['activity']} / {xs[0]['threat']}",
                                   "activity_acc": float(np.mean([x["activity"] == x["pred_activity"] for x in xs])),
                                   "threat_acc": float(np.mean([x["threat"] == x["pred_threat"] for x in xs])),
                                   "predicted": dict(Counter(f"{x['pred_activity']} / {x['pred_threat']}" for x in xs).most_common()),
                                   "predicted_threat": dict(Counter(x["pred_threat"] for x in xs).most_common())}
                               for s, xs in per.items()}
    return out


def markdown(results) -> str:
    pc = lambda v: "–" if v is None else f"{100 * v:.1f}"  # noqa: E731
    lines = ["| Model | Test set | n | Activity acc. | Threat acc. (network) | Threat acc. (deployed) | Threat macro-F1 (deployed) | False alarms on benign | Threats detected |",
             "|---|---|--:|--:|--:|--:|--:|--:|--:|"]
    for r in results:
        tn, td = r["threat_network"], r["threat_deployed"]
        lines.append(f"| `{r['model']}` | {Path(r['manifest']).parent.name} | {r['n']} | {pc(r['activity_acc'])} | {pc(tn['acc'])} | {pc(td['acc'])} | "
                     f"{pc(td['macro_f1'])} | {pc(td['false_alarm_rate'])} | {pc(td['detection_rate'])} |")
    for r in results:
        if "per_message_group" in r:
            kind = "Real SMS messages" if all(g.startswith("SMS") for g in r["per_message_group"]) else "Typed messages"
            lines += ["", f"{kind}, `{r['model']}` (network alone / deployed network + rules):", "",
                      "| Set / app | n | Threat acc. | Threats detected | False alarms on benign |", "|---|--:|--:|--:|--:|"]
            for g, v in r["per_message_group"].items():
                n, d = v["network"], v["deployed"]
                lines.append(f"| {g} | {v['n']} | {pc(n['acc'])} / {pc(d['acc'])} | {pc(n['detection_rate'])} / {pc(d['detection_rate'])} | "
                             f"{pc(n['false_alarm_rate'])} / {pc(d['false_alarm_rate'])} |")
    for r in results:
        if "per_scenario" in r and "per_message_group" not in r:
            lines += ["", f"Per scenario, `{r['model']}` on {Path(r['manifest']).parent.name} (activity / threat accuracy over {r['n'] // max(1, len(r['per_scenario']))} layouts each):", "",
                      "| Scenario | Expected | Activity | Threat | Most frequent prediction |", "|---|---|--:|--:|---|"]
            for s, v in r["per_scenario"].items():
                top = next(iter(v["predicted"]))
                lines.append(f"| {s} | {v['expected'].replace('_', ' ')} | {pc(v['activity_acc'])} | {pc(v['threat_acc'])} | {top.replace('_', ' ')} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", nargs="+", required=True)
    ap.add_argument("--manifest", nargs="+", required=True)
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--out", default=None, help="JSON with all metrics")
    ap.add_argument("--markdown", default=None, help="also write the summary tables as markdown")
    a = ap.parse_args(argv)
    results = []
    for m in a.model:
        for man in a.manifest:
            r = evaluate(m, man, a.threads)
            results.append(r)
            td, tn = r["threat_deployed"], r["threat_network"]
            print(f"{r['model']:28s} {Path(man).parent.name:14s} n={r['n']:4d}  activity acc {r['activity_acc']:.3f} F1 {r['activity_macro_f1']:.3f} | "
                  f"threat net acc {tn['acc']:.3f} F1 {tn['macro_f1']:.3f} | deployed acc {td['acc']:.3f} F1 {td['macro_f1']:.3f} "
                  f"FAR {td['false_alarm_rate'] if td['false_alarm_rate'] is not None else float('nan'):.3f} DR {td['detection_rate'] if td['detection_rate'] is not None else float('nan'):.3f}", flush=True)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(results, indent=1), encoding="utf-8")
    if a.markdown:
        Path(a.markdown).parent.mkdir(parents=True, exist_ok=True)
        Path(a.markdown).write_text(markdown(results), encoding="utf-8")


if __name__ == "__main__":
    main()
