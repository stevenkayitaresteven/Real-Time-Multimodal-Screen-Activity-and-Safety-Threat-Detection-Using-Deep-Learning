"""ScreenGuard Live Lab: a virtual desktop in the browser, analysed live by the real ScreenGuard pipeline.

    python demo/server.py                    # then open http://localhost:8000
    python demo/server.py --model exports/screenguard_ocrft.onnx --port 8080

The page captures its own virtual-desktop pixels (tab capture, or a DOM snapshot as a fallback) and streams
JPEG frames over a WebSocket. Each frame goes through exactly the deployment pipeline used by
``screenguard monitor``: perceptual-hash change detection -> Tesseract OCR -> multimodal network (ONNX) ->
rules + URL lookalike analysis -> decision fusion -> EMA smoothing and alert hysteresis. NSFW verdicts come from
the optional NudeNet expert (``pip install nudenet``) because the network's NSFW head needs a licensed dataset.

Two-user lab: every window signs in with a name, and Chatter and Mailbox then deliver messages between people
through ``/ws/net`` (see ``demo/relay.py``). Each window runs its own ScreenGuard session, so the receiver's
screen is analysed exactly as any other screen. To use two computers, start the server with ``--host 0.0.0.0``.

Nothing is written to disk: frames live in memory for one analysis step, messages for the life of the process.
(The one exception: a Tesseract build that cannot read stdin gets each frame through a temporary file, deleted
right after OCR.) PyTorch is optional: the network, "Inside the AI" and the "Why?" occlusion map all run on
ONNX Runtime; with PyTorch and the .pt checkpoint, "Why?" uses Grad-CAM. ``python demo/server.py --check``
tests every part once.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
import mimetypes
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Dict, Optional

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from fastapi import FastAPI, WebSocket, WebSocketDisconnect  # noqa: E402  (module level: annotations are resolved here)
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from PIL import Image  # noqa: E402

from relay import Relay  # noqa: E402
from screenguard.analysis.decision import MODES  # noqa: E402
from screenguard.data.preprocess import letterbox, preprocess  # noqa: E402
from screenguard.explain.attention import OnnxAttention, fusion_attention, top_pieces  # noqa: E402
from screenguard.explain.heatmap import overlay  # noqa: E402
from screenguard.explain.occlusion import text_occlusion, visual_occlusion  # noqa: E402
from screenguard.nsfw_expert import load_nsfw_expert  # noqa: E402
from screenguard.ocr.engine import build_ocr  # noqa: E402
from screenguard.realtime.backends import load_backend  # noqa: E402
from screenguard.realtime.pipeline import AnalyzerConfig, ScreenAnalyzer  # noqa: E402

# adapted to the virtual desktop; the OCR-fine-tuned base model it starts from; then locally trained exports
DEFAULT_MODELS = [ROOT / "models" / "screenguard_demo.onnx", ROOT / "models" / "screenguard_base.onnx",
                  ROOT.parent / "exports" / "screenguard_ocrft.onnx", ROOT.parent / "exports" / "screenguard.onnx"]


def find_model(path: Optional[str]) -> Path:
    if path:
        return Path(path)
    for p in DEFAULT_MODELS:
        if p.exists():
            return p
    raise SystemExit("No model found. Train/export one (see README) or pass --model path/to/model.onnx")


def b64_image(img: Image.Image, fmt: str = "PNG", quality: int = 85) -> str:
    buf = io.BytesIO()
    img.save(buf, format=fmt, quality=quality)
    return f"data:image/{fmt.lower()};base64,{base64.b64encode(buf.getvalue()).decode()}"


def hexbits(bits) -> Optional[str]:
    """A boolean hash as hex (256 bits -> 64 characters) for the page to draw."""
    if bits is None:
        return None
    return np.packbits(np.asarray(bits, dtype=bool)).tobytes().hex()


def decode_data_url(s: str) -> Image.Image:
    raw = base64.b64decode(s.split(",", 1)[1] if s.startswith("data:") else s)
    return Image.open(io.BytesIO(raw)).convert("RGB")


class Engine:
    """Shared, thread-safe model resources (ONNX session, OCR engine, NSFW expert)."""

    def __init__(self, model: Path, ocr: str = "auto", nsfw: str = "auto", threads: int = 2, concurrency: int = 2):
        self.model_path = model
        self.backend = load_backend(str(model), threads=threads)
        self.ocr = build_ocr(ocr)
        self.nsfw = load_nsfw_expert(nsfw)
        # A few frames at once (OCR is a subprocess and ONNX Runtime sessions are thread-safe), so two signed-in
        # users do not wait for each other; more than that only adds latency on a small CPU.
        self.slots = threading.BoundedSemaphore(max(1, concurrency))
        self.explain_lock = threading.Lock()  # Grad-CAM back-propagates through a shared PyTorch model
        meta = self.backend.meta
        self.info = {
            "model": model.name, "backend": meta.get("backend"), "vision": meta.get("vision"), "fusion": meta.get("fusion"),
            "img_size": meta.get("img_size"), "tasks": meta.get("tasks"), "tasks_trained": meta.get("tasks_trained"),
            "params": meta.get("params", 1_280_000), "ocr": self.ocr.name, "nsfw_expert": getattr(self.nsfw, "name", None),
            "trained_on": meta.get("trained_on"), "decision_modes": list(MODES),
        }
        # "Inside the AI": the exported attention read-out (ONNX Runtime, no PyTorch) when it sits next to the model
        self.attention = self._load_attention(model, threads)
        # Grad-CAM for "Why?" needs PyTorch and the .pt checkpoint; without them "Why?" uses an occlusion map
        self.explainer = self._load_explainer(model, need_attention=self.attention is None)
        self.info["explain"] = True
        self.info["explain_method"] = "gradcam" if self.explainer is not None else "occlusion"
        self.info["inside"] = self.attention is not None or self.explainer is not None

    @staticmethod
    def _load_attention(model: Path, threads: int):
        path = model.with_name(model.stem + ".attn.onnx")
        if not path.exists():
            return None
        try:
            return OnnxAttention(str(path), threads=threads)
        except Exception as exc:  # an old or foreign file: fall back to PyTorch if it is there
            print(f"[demo] {path.name} not used: {exc}")
            return None

    @staticmethod
    def _load_explainer(model: Path, need_attention: bool = False):
        ckpt = model.with_suffix(".pt")
        if not ckpt.exists():
            return None
        try:
            import torch  # noqa: F401  (optional: only for Grad-CAM)
        except Exception:
            if need_attention:
                print("[demo] PyTorch is not installed: 'Why?' uses occlusion maps. "
                      f"'Inside the AI' needs {model.stem}.attn.onnx next to the model.")
            return None
        try:
            from screenguard.training import load_checkpoint
            m, ck = load_checkpoint(str(ckpt), map_location="cpu")
            return m.eval(), ck["config_obj"]
        except Exception as exc:  # incompatible checkpoint: Grad-CAM is optional
            print(f"[demo] Grad-CAM disabled ({exc.__class__.__name__}: {exc}); 'Why?' uses occlusion maps")
            return None

    def new_session(self) -> "Session":
        return Session(self)


class Session:
    """Per-connection temporal state (change detector, EMA, alert hysteresis)."""

    def __init__(self, engine: Engine):
        self.engine = engine
        self.analyzer = ScreenAnalyzer(engine.backend, engine.ocr, AnalyzerConfig(cooldown_s=8.0, max_interval_s=6.0),
                                       nsfw_expert=engine.nsfw)
        self.last_image: Optional[Image.Image] = None
        self.last_text = ""
        self.last_attributed: Optional[str] = None
        self.inside_on = False  # the page shows "Inside the network": send fusion attention after each analysed frame
        self.stats = {"frames": 0, "analyzed": 0, "agree": 0, "judged": 0}

    def reset(self) -> None:
        self.analyzer = ScreenAnalyzer(self.engine.backend, self.engine.ocr, self.analyzer.cfg, nsfw_expert=self.engine.nsfw)
        self.last_attributed = None

    def set_decision(self, mode: str) -> Dict:
        """Switch where the threat verdict comes from: the network alone, the rules alone, or both (hybrid)."""
        if mode not in MODES:
            return {"type": "error", "message": f"decision must be one of {', '.join(MODES)}"}
        self.analyzer.cfg.decision = mode
        self.reset()  # start the temporal state afresh so the next verdict comes only from the new source
        return {"type": "mode", "decision": mode}

    def process(self, msg: Dict) -> Dict:
        t0 = time.perf_counter()
        img = decode_data_url(msg["image"])
        decode_ms = (time.perf_counter() - t0) * 1000
        text = msg.get("dom_text") if msg.get("text_source") == "dom" else None
        with self.engine.slots:
            res = self.analyzer.analyze(img, text=text)
        res["latency_ms"]["decode"] = round(decode_ms, 2)
        self.stats["frames"] += 1
        out = {k: v for k, v in res.items() if not k.startswith("_")}
        out["type"] = "result"
        out["decision"] = self.analyzer.cfg.decision
        out["id"] = msg.get("id")
        out["client_ts"] = msg.get("ts")
        out["frame_size"] = [img.width, img.height]
        if res["analyzed"]:
            self.stats["analyzed"] += 1
            self.last_image, self.last_text = img, res.get("_text", "")
            out["model_input"] = b64_image(letterbox(img, tuple(self.engine.backend.meta["img_size"])))
            out["text_preview"] = res.get("_text", "")[:1200]
            out["text_source"] = "dom" if text is not None else res["ocr"]["engine"]
        out["trace"] = self.trace(res)
        truth = msg.get("focused_app")  # window-manager ground truth, only used for the live agreement counter
        if truth:
            self.stats["judged"] += 1
            self.stats["agree"] += int(truth == res["activity"]["label"])
        out["stats"] = dict(self.stats)
        out["server_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return out

    def trace(self, res: Dict) -> Dict:
        """What every stage of the pipeline did with this frame, for the page's "How it works" view.

        Values come from the analyser's own state: the change detector's hashes and thresholds, the network's
        per-frame probabilities before smoothing, the rule evidence and the noisy-OR result, and the smoothed risk
        with the alert state machine's thresholds and counters."""
        an, cfg = self.analyzer, self.analyzer.cfg
        raw = an._raw or {}
        tasks = self.engine.backend.meta["tasks"]
        sm = an.alerts["threat"]
        p_fused = raw.get("p_threat")
        probs = raw.get("probs", {})
        return {
            "change": {"hash": hexbits(an.change.last_hash), "ref": hexbits(an.change.ref_hash), "bits": res["change"]["hash_bits"],
                       "bits_on": cfg.change_hash_bits, "delta": res["change"]["pixel_delta"], "delta_on": cfg.change_pixel_delta,
                       "max_interval_s": cfg.max_interval_s, "size": 16},
            "net": {t: {c: round(float(p), 4) for c, p in zip(tasks[t], probs[t])} for t in ("activity", "threat") if t in probs},
            "fused": None if p_fused is None else {c: round(float(p), 4) for c, p in zip(tasks["threat"], p_fused)},
            "alert": {"risk_raw": None if p_fused is None else round(float(1 - p_fused[0]), 4), "risk": res["threat"]["risk"],
                      "alpha": cfg.ema_alpha, "on": sm.on, "off": sm.off, "min_on": sm.min_on, "min_off": sm.min_off,
                      "active": sm.active, "label": sm.label, "above": sm._above, "below": sm._below},
        }

    def inside(self, frame_id=None) -> Dict:
        """Fusion attention of each task token for the last analysed frame (screenguard/explain/attention.py)."""
        eng = self.engine
        if self.last_image is None:
            return {"type": "inside", "error": "No screen analysed yet."}
        if eng.attention is None and eng.explainer is None:
            return {"type": "inside", "error": f"Needs {eng.model_path.stem}.attn.onnx next to the model "
                                               "(made by `screenguard export`), or PyTorch and the .pt checkpoint."}
        t0 = time.perf_counter()
        if eng.attention is not None:
            r = eng.attention(self.last_image, self.last_text, self.analyzer.temps)
        else:
            model, cfg = eng.explainer
            with eng.explain_lock:
                r = fusion_attention(model, self.last_image, self.last_text, tuple(cfg.data.img_size),
                                     cfg.data.max_text_len, self.analyzer.temps)
        tasks = self.engine.backend.meta["tasks"]
        out = {"type": "inside", "id": frame_id, "grid": r["grid"], "pieces": r["pieces"], "n_text_tokens": r["n_text_tokens"],
               "has_text": r["has_text"], "trained": self.engine.backend.meta.get("tasks_trained", list(tasks)), "tasks": {}}
        for t, a in r["tasks"].items():
            vmax = max(a["visual"] or [0]) or 1.0
            tmax = max(a["text"] or [0]) or 1.0
            out["tasks"][t] = {"visual": [round(v / vmax, 3) for v in a["visual"]], "text": [round(v / tmax, 3) for v in a["text"]],
                               "share_text": round(a["share_text"], 3), "top": [[p, round(w / tmax, 3)] for p, w in top_pieces(r["pieces"], a["text"], 6)],
                               "probs": {c: round(float(p), 4) for c, p in zip(tasks[t], a["probs"])}}
        out["ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return out

    def attribute(self, frame_id=None, min_p: float = 0.5) -> Optional[Dict]:
        """Which on-screen text made the *network* suspect a threat (occlusion, see screenguard/explain/occlusion.py).

        Runs only when the network on its own gives a threat class at least ``min_p`` and the screen text changed
        since the last explanation. The rules are not involved, so this shows what the trained model learned.
        """
        raw = getattr(self.analyzer, "_raw", None)
        if not raw or not raw.get("text"):
            return None
        classes = self.engine.backend.meta["tasks"]["threat"]
        p = raw["p_threat_model"]
        k = 1 + int(np.argmax(p[1:]))
        if p[k] < min_p or raw["text"] == self.last_attributed:
            return None
        self.last_attributed = raw["text"]
        backend, temp = self.engine.backend, self.analyzer.temps.get("threat", 1.0)
        x = preprocess(raw["image"], tuple(backend.meta["img_size"]))
        t0 = time.perf_counter()
        with self.engine.slots:
            r = text_occlusion(lambda X, I: backend.infer(X.astype(np.float32), I)["threat"] / temp, x, raw["text"],
                               self.analyzer.tok.encode, target=k)
        return {"type": "attribution", "id": frame_id, "task": "threat", "label": classes[k], "p": round(r["p"], 4),
                "passage": r["passage"], "p_passage": None if r["p_passage"] is None else round(r["p_passage"], 4),
                "words": r["words"], "variants": r["variants"], "ms": round((time.perf_counter() - t0) * 1000, 1)}

    def explain(self, task: str = "threat") -> Dict:
        """A heat map of the screen regions behind the current decision: Grad-CAM with PyTorch, else occlusion."""
        tasks = self.engine.backend.meta["tasks"]
        if self.last_image is None:
            return {"type": "explain", "error": "No screen analysed yet."}
        if task not in tasks:
            return {"type": "explain", "error": f"Unknown task {task!r}"}
        if self.engine.explainer is None:
            return self._explain_occlusion(task)
        from screenguard.explain.gradcam import explain

        model, cfg = self.engine.explainer
        with self.engine.explain_lock:
            r = explain(model, self.last_image, self.last_text, tuple(cfg.data.img_size), cfg.data.max_text_len, task=task)
        over = r["overlay"]
        over.thumbnail((960, 960))
        return {"type": "explain", "task": task, "method": "gradcam", "label": tasks[task][r["class_index"]],
                "overlay": b64_image(over, "JPEG"), "top_words": r.get("top_words", [])}

    def _explain_occlusion(self, task: str) -> Dict:
        """Hide one screen tile at a time (and one word at a time) and keep what lowers the decision most."""
        backend, temp = self.engine.backend, self.analyzer.temps.get(task, 1.0)
        size = tuple(backend.meta["img_size"])
        x = preprocess(self.last_image, size)
        ids = self.analyzer.tok.encode(self.last_text)

        def logits(X, I):
            return backend.infer(X.astype(np.float32), I)[task] / temp

        grid = self.engine.attention.meta["grid"] if self.engine.attention is not None else (5, 8)
        with self.engine.slots:
            r = visual_occlusion(logits, x, ids, grid)
            words = text_occlusion(logits, x, self.last_text, self.analyzer.tok.encode, target=r["target"])["words"] \
                if self.last_text.strip() else []
        over, _ = overlay(self.last_image, r["drop"], size)
        over.thumbnail((960, 960))
        return {"type": "explain", "task": task, "method": "occlusion", "label": backend.meta["tasks"][task][r["target"]],
                "overlay": b64_image(over, "JPEG"), "top_words": [w for w, _ in words]}


# Windows takes file types from the registry, where some programs register .js as text/plain; browsers then refuse
# to run the page's JavaScript modules. Pin the types the page needs.
for _ext, _type in ((".js", "text/javascript"), (".mjs", "text/javascript"), (".css", "text/css"), (".svg", "image/svg+xml"),
                    (".json", "application/json"), (".woff2", "font/woff2"), (".png", "image/png"), (".jpg", "image/jpeg"),
                    (".mp4", "video/mp4"), (".html", "text/html")):
    mimetypes.add_type(_type, _ext)


def create_app(engine: Engine, relay: Optional[Relay] = None) -> FastAPI:
    app = FastAPI(title="ScreenGuard Live Lab")
    static = ROOT / "static"
    relay = relay or Relay()

    @app.get("/")
    def index():
        return FileResponse(static / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/api/info")
    def info():
        return JSONResponse(engine.info)

    @app.post("/api/analyze")
    async def analyze(payload: Dict):
        """Stateless single-image analysis: {"image": data-url, "text": optional}."""
        s = engine.new_session()
        return JSONResponse(await asyncio.to_thread(s.process, {"image": payload["image"], "dom_text": payload.get("text"),
                                                                "text_source": "dom" if payload.get("text") else "ocr"}))

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        session = engine.new_session()
        await sock.send_text(json.dumps({"type": "hello", **engine.info}))
        pending: Dict[str, Optional[Dict]] = {"frame": None}
        wake = asyncio.Event()
        closed = False
        dropped = 0

        async def worker():
            nonlocal dropped
            while not closed:
                await wake.wait()
                wake.clear()
                msg, pending["frame"] = pending["frame"], None
                if msg is None:
                    continue
                try:
                    out = await asyncio.to_thread(session.process, msg)
                    out["dropped"] = dropped
                    await sock.send_text(json.dumps(out))
                    if out.get("analyzed") and session.inside_on:  # "Inside the network" is open on the page
                        await sock.send_text(json.dumps(await asyncio.to_thread(session.inside, out["id"])))
                    if out.get("analyzed"):  # explain the network's suspicion right after the verdict
                        att = await asyncio.to_thread(session.attribute, out["id"])
                        if att:
                            await sock.send_text(json.dumps(att))
                except Exception as exc:  # keep the session alive on a bad frame
                    await sock.send_text(json.dumps({"type": "error", "message": str(exc)}))

        task = asyncio.create_task(worker())
        try:
            while True:
                msg = json.loads(await sock.receive_text())
                kind = msg.get("type")
                if kind == "frame":
                    if pending["frame"] is not None:
                        dropped += 1  # latest frame wins: never queue stale screens
                    pending["frame"] = msg
                    wake.set()
                elif kind == "reset":
                    session.reset()
                elif kind == "mode":
                    await sock.send_text(json.dumps(session.set_decision(str(msg.get("decision")))))
                elif kind == "inside":
                    session.inside_on = bool(msg.get("on", True))
                    if session.inside_on and session.last_image is not None:
                        await sock.send_text(json.dumps(await asyncio.to_thread(session.inside)))
                elif kind == "explain":
                    await sock.send_text(json.dumps(await asyncio.to_thread(session.explain, msg.get("task", "threat"))))
        except WebSocketDisconnect:
            pass
        finally:
            closed = True
            wake.set()
            task.cancel()

    @app.websocket("/ws/net")
    async def net(sock: WebSocket):
        await sock.accept()
        await relay.serve(sock)

    app.mount("/", StaticFiles(directory=static), name="static")
    return app


def lan_ip() -> str:
    """This machine's address on the local network (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        return s.getsockname()[0]
    except OSError:
        return "<this-computer's-IP>"
    finally:
        s.close()


CHECK_MESSAGE = ("Security alert: your account will be suspended today. Verify your identity now at "
                 "http://paypa1-account-verify.com/login and reply with the 6-digit code we sent you.")


def self_check(engine: Engine) -> bool:
    """Run every part of the demo once on a test screen and print a short report (used by demo/install.py)."""
    from PIL import ImageDraw, ImageFont

    def font(size):
        try:
            return ImageFont.load_default(size=size)  # Pillow >= 10.1: a scalable font
        except TypeError:
            return ImageFont.load_default()

    img = Image.new("RGB", (1280, 720), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 1280, 56], fill="#1f2937")
    d.text((24, 14), "Chatter  -  Alex Morgan", fill="white", font=font(26))
    y = 100
    for line in ("Security alert: your account will be suspended today.", "Verify your identity now at",
                 "http://paypa1-account-verify.com/login", "and reply with the 6-digit code we sent you."):
        d.text((60, y), line, fill="black", font=font(30))
        y += 48
    ok = True

    def report(name, good, text):
        print(f"  {name:<15}{'OK  ' if good else 'FAIL'}  {text}", flush=True)

    import onnxruntime as ort
    try:
        s = engine.new_session()
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=90)
        url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
        r = s.process({"image": url, "text_source": "dom", "dom_text": CHECK_MESSAGE})
        net = s.trace(r)["net"]["threat"]
        top = max((k for k in net if k != "benign"), key=net.get)
        report("Model", True, f"{engine.model_path.name} on ONNX Runtime {ort.__version__}, "
                              f"{r['latency_ms'].get('model', 0):.0f} ms per frame")
        report("Test message", net[top] > 0.5, f"network: {top} {net[top]:.0%} (a phishing message, so a threat is expected)")
    except Exception as exc:  # noqa: BLE001
        report("Model", False, f"{exc.__class__.__name__}: {exc}")
        return False
    ok = ok and net[top] > 0.5
    if engine.ocr.name == "none":
        report("OCR", True, "off (Tesseract not installed, or --ocr none): the page's own text is used instead")
    else:
        try:
            res = engine.ocr.read(img)
            words = len(res.words)
            report("OCR", words >= 5, f"Tesseract at {getattr(engine.ocr, 'cmd', '?')}: read {words} words "
                                     f"in {res.latency_ms:.0f} ms")
        except Exception as exc:  # noqa: BLE001
            report("OCR", False, f"{exc.__class__.__name__}: {exc}")
    report("NSFW expert", True, (engine.nsfw.name if engine.nsfw else "NudeNet not installed (optional)"))
    i = s.inside()
    good = "error" not in i
    ok = ok and good
    report("Inside the AI", good, i.get("error") or ("attention read-out on ONNX Runtime" if engine.attention
                                                      else "attention read-out on PyTorch"))
    e = s.explain("threat")
    good = "error" not in e
    ok = ok and good
    report("Why?", good, e.get("error") or ("Grad-CAM (PyTorch)" if e.get("method") == "gradcam" else
                                           "occlusion map on ONNX Runtime"))
    return ok


def pick_port(host: str, port: int, tries: int = 20) -> int:
    """``port`` if it is free on ``host``, otherwise the next free one (another program, or an earlier demo, may hold it)."""
    bind = "" if host in ("0.0.0.0", "::") else host
    family = socket.AF_INET6 if ":" in bind else socket.AF_INET
    for p in range(port, port + tries):
        with socket.socket(family, socket.SOCK_STREAM) as s:
            try:
                s.bind((bind, p))
                return p
            except OSError:
                continue
    raise SystemExit(f"[demo] ports {port}-{port + tries - 1} are all in use; pass a free one with --port")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", help="ONNX model (default: demo/models/screenguard_demo.onnx)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--ocr", default="auto", choices=["auto", "tesseract", "none"])
    ap.add_argument("--nsfw", default="auto", choices=["auto", "nudenet", "none"])
    ap.add_argument("--threads", type=int, default=2, help="ONNX Runtime threads per frame")
    ap.add_argument("--concurrency", type=int, default=2, help="frames analysed at the same time (one per signed-in user)")
    ap.add_argument("--open", action="store_true", help="open the browser")
    ap.add_argument("--check", action="store_true", help="test every part of the demo once and exit")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # a Windows console may not encode every character we print
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except (ValueError, OSError):
                pass

    import uvicorn

    engine = Engine(find_model(args.model), args.ocr, args.nsfw, args.threads, args.concurrency)
    if args.check:
        raise SystemExit(0 if self_check(engine) else 1)
    print(f"[demo] model={engine.info['model']} ocr={engine.info['ocr']} nsfw={engine.info['nsfw_expert']} explain={engine.info['explain']}")
    if engine.info["ocr"] == "none":
        print("[demo] Tesseract not found: the page will fall back to accessibility (DOM) text.")
    port = pick_port(args.host, args.port)
    if port != args.port:
        print(f"[demo] port {args.port} is busy, using {port}")
    args.port = port
    url = f"http://{'localhost' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}"
    print(f"[demo] open {url} in Chrome or Edge")
    if args.host in ("0.0.0.0", "::"):
        print(f"[demo] other computers on your network: http://{lan_ip()}:{args.port} "
              "(they use DOM snapshots: browsers allow tab capture only on localhost or HTTPS)")
    if args.open:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    os.environ.setdefault("OMP_NUM_THREADS", str(args.threads))
    uvicorn.run(create_app(engine), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
