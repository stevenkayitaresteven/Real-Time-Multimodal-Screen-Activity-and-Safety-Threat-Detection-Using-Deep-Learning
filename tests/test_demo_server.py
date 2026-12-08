"""Live Lab demo server: info, stateless analysis and the WebSocket frame protocol."""
import base64
import importlib.util
import io
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def load_server():
    spec = importlib.util.spec_from_file_location("demo_server", ROOT / "demo" / "server.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["demo_server"] = mod
    spec.loader.exec_module(mod)
    return mod


def data_url(color="white", text="Sign in to PayPal  https://paypa1-secure-login.xyz/verify"):
    img = Image.new("RGB", (640, 400), color)
    ImageDraw.Draw(img).text((20, 20), text, fill="black")
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


@pytest.fixture(scope="module")
def client(tiny_checkpoint):
    srv = load_server()
    engine = srv.Engine(Path(tiny_checkpoint), ocr="none", nsfw="none", threads=1)
    return TestClient(srv.create_app(engine))


def test_info_and_index(client):
    info = client.get("/api/info").json()
    assert set(info["tasks"]) == {"activity", "nsfw", "threat"}
    assert info["nsfw_expert"] is None and info["ocr"] == "none"
    assert client.get("/").status_code == 200
    assert client.get("/js/guard.js").status_code == 200


def test_stateless_analyze_uses_supplied_text(client):
    r = client.post("/api/analyze", json={"image": data_url(), "text": "Your account is suspended. Verify at https://paypa1-secure-login.xyz/verify"}).json()
    assert r["type"] == "result" and r["analyzed"]
    assert r["text_source"] == "dom"
    assert r["model_input"].startswith("data:image/png;base64,")
    assert any("paypa1" in u["domain"] for u in r["threat"]["urls"])
    assert r["nsfw"] == {"available": False}


def test_websocket_protocol(client):
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello" and "model" in hello
        img = data_url("white", "hello")
        ws.send_json({"type": "frame", "id": 1, "ts": 0, "image": img, "focused_app": "email", "text_source": "dom", "dom_text": "Inbox  Compose"})
        r1 = ws.receive_json()
        assert r1["type"] == "result" and r1["id"] == 1 and r1["analyzed"]
        ws.send_json({"type": "frame", "id": 2, "ts": 0, "image": img, "focused_app": "email", "text_source": "dom", "dom_text": "Inbox  Compose"})
        r2 = ws.receive_json()
        assert r2["id"] == 2 and not r2["analyzed"]  # identical frame: skipped by the change detector
        assert r2["stats"]["frames"] == 2 and r2["stats"]["judged"] == 2
        ws.send_json({"type": "explain", "task": "activity"})
        ex = ws.receive_json()
        assert ex["type"] == "explain" and ("overlay" in ex or "error" in ex)
