"""ScreenGuard Live Lab: a virtual desktop in the browser, analysed live by the real ScreenGuard pipeline.

    python demo/server.py                    # then open http://localhost:8000
    python demo/server.py --model exports/screenguard_ocrft.onnx --port 8080

The page captures its own virtual-desktop pixels (tab capture, or a DOM snapshot as a fallback) and streams
JPEG frames over a WebSocket. Each frame goes through exactly the deployment pipeline used by
``screenguard monitor``: perceptual-hash change detection -> Tesseract OCR -> multimodal network (ONNX) ->
rules + URL lookalike analysis -> decision fusion -> EMA smoothing and alert hysteresis. NSFW verdicts come from
the optional NudeNet expert (``pip install nudenet``) because the network's NSFW head needs a licensed dataset.

Nothing is written to disk: frames live in memory for one analysis step.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Dict, Optional

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))

import numpy as np  # noqa: E402
from fastapi import FastAPI, WebSocket, WebSocketDisconnect  # noqa: E402  (module level: annotations are resolved here)
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from PIL import Image  # noqa: E402

from screenguard.data.preprocess import letterbox  # noqa: E402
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


def decode_data_url(s: str) -> Image.Image:
    raw = base64.b64decode(s.split(",", 1)[1] if s.startswith("data:") else s)
    return Image.open(io.BytesIO(raw)).convert("RGB")


class Engine:
    """Shared, thread-safe model resources (ONNX session, OCR engine, NSFW expert)."""

    def __init__(self, model: Path, ocr: str = "auto", nsfw: str = "auto", threads: int = 2):
        self.model_path = model
        self.backend = load_backend(str(model), threads=threads)
        self.ocr = build_ocr(ocr)
        self.nsfw = load_nsfw_expert(nsfw)
        self.lock = threading.Lock()  # one frame through the model at a time keeps latency predictable on CPU
        meta = self.backend.meta
        self.info = {
            "model": model.name, "backend": meta.get("backend"), "vision": meta.get("vision"), "fusion": meta.get("fusion"),
            "img_size": meta.get("img_size"), "tasks": meta.get("tasks"), "tasks_trained": meta.get("tasks_trained"),
            "params": meta.get("params", 1_280_000), "ocr": self.ocr.name, "nsfw_expert": getattr(self.nsfw, "name", None),
            "trained_on": meta.get("trained_on"),
        }
        self.explainer = self._load_explainer(model)
        self.info["explain"] = self.explainer is not None

    @staticmethod
    def _load_explainer(model: Path):
        ckpt = model.with_suffix(".pt")
        if not ckpt.exists():
            return None
        try:
            from screenguard.training import load_checkpoint
            m, ck = load_checkpoint(str(ckpt), map_location="cpu")
            return m.eval(), ck["config_obj"]
        except Exception as exc:  # torch missing or incompatible checkpoint: explanations are optional
            print(f"[demo] explanations disabled: {exc}")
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
        self.stats = {"frames": 0, "analyzed": 0, "agree": 0, "judged": 0}

    def reset(self) -> None:
        self.analyzer = ScreenAnalyzer(self.engine.backend, self.engine.ocr, self.analyzer.cfg, nsfw_expert=self.engine.nsfw)

    def process(self, msg: Dict) -> Dict:
        t0 = time.perf_counter()
        img = decode_data_url(msg["image"])
        decode_ms = (time.perf_counter() - t0) * 1000
        text = msg.get("dom_text") if msg.get("text_source") == "dom" else None
        with self.engine.lock:
            res = self.analyzer.analyze(img, text=text)
        res["latency_ms"]["decode"] = round(decode_ms, 2)
        self.stats["frames"] += 1
        out = {k: v for k, v in res.items() if not k.startswith("_")}
        out["type"] = "result"
        out["id"] = msg.get("id")
        out["client_ts"] = msg.get("ts")
        out["frame_size"] = [img.width, img.height]
        if res["analyzed"]:
            self.stats["analyzed"] += 1
            self.last_image, self.last_text = img, res.get("_text", "")
            out["model_input"] = b64_image(letterbox(img, tuple(self.engine.backend.meta["img_size"])))
            out["text_preview"] = res.get("_text", "")[:1200]
            out["text_source"] = "dom" if text is not None else res["ocr"]["engine"]
        truth = msg.get("focused_app")  # window-manager ground truth, only used for the live agreement counter
        if truth:
            self.stats["judged"] += 1
            self.stats["agree"] += int(truth == res["activity"]["label"])
        out["stats"] = dict(self.stats)
        out["server_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return out

    def explain(self, task: str = "threat") -> Dict:
        if self.engine.explainer is None or self.last_image is None:
            return {"type": "explain", "error": "Explanations need demo/models/*.pt and PyTorch."}
        from screenguard.explain.gradcam import explain

        model, cfg = self.engine.explainer
        with self.engine.lock:
            r = explain(model, self.last_image, self.last_text, tuple(cfg.data.img_size), cfg.data.max_text_len, task=task)
        over = r["overlay"]
        over.thumbnail((960, 960))
        tasks = self.engine.backend.meta["tasks"]
        return {"type": "explain", "task": task, "label": tasks[task][r["class_index"]], "overlay": b64_image(over, "JPEG"),
                "top_words": r.get("top_words", [])}


def create_app(engine: Engine) -> FastAPI:
    app = FastAPI(title="ScreenGuard Live Lab")
    static = ROOT / "static"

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
                elif kind == "explain":
                    await sock.send_text(json.dumps(await asyncio.to_thread(session.explain, msg.get("task", "threat"))))
        except WebSocketDisconnect:
            pass
        finally:
            closed = True
            wake.set()
            task.cancel()

    app.mount("/", StaticFiles(directory=static), name="static")
    return app


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", help="ONNX model (default: demo/models/screenguard_demo.onnx)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--ocr", default="auto", choices=["auto", "tesseract", "none"])
    ap.add_argument("--nsfw", default="auto", choices=["auto", "nudenet", "none"])
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--open", action="store_true", help="open the browser")
    args = ap.parse_args(argv)

    import uvicorn

    engine = Engine(find_model(args.model), args.ocr, args.nsfw, args.threads)
    print(f"[demo] model={engine.info['model']} ocr={engine.info['ocr']} nsfw={engine.info['nsfw_expert']} explain={engine.info['explain']}")
    if engine.info["ocr"] == "none":
        print("[demo] Tesseract not found: the page will fall back to accessibility (DOM) text.")
    url = f"http://{args.host}:{args.port}"
    print(f"[demo] open {url} in Chrome or Edge")
    if args.open:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    os.environ.setdefault("OMP_NUM_THREADS", str(args.threads))
    uvicorn.run(create_app(engine), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
