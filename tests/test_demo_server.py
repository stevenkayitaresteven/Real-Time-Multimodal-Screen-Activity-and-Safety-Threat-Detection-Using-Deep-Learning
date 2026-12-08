"""Live Lab demo server: info, stateless analysis, the WebSocket frame protocol and the two-user message relay."""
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
    # One event loop for every connection, as under uvicorn: the relay writes to the recipient's socket from the
    # sender's handler, which is only safe when both run on the same loop.
    with TestClient(srv.create_app(engine)) as c:
        yield c


def receive(ws, *types):
    """Next message of one of ``types``; word attributions may follow any analysed frame and are skipped."""
    while True:
        m = ws.receive_json()
        if m["type"] in types:
            return m
        assert m["type"] == "attribution", m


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
        r1 = receive(ws, "result")
        assert r1["id"] == 1 and r1["analyzed"]
        ws.send_json({"type": "frame", "id": 2, "ts": 0, "image": img, "focused_app": "email", "text_source": "dom", "dom_text": "Inbox  Compose"})
        r2 = receive(ws, "result")
        assert r2["id"] == 2 and not r2["analyzed"]  # identical frame: skipped by the change detector
        assert r2["stats"]["frames"] == 2 and r2["stats"]["judged"] == 2
        ws.send_json({"type": "explain", "task": "activity"})
        ex = receive(ws, "explain")
        assert ex["type"] == "explain" and ("overlay" in ex or "error" in ex)


def test_trace_and_inside_the_network(client):
    """Every result says what each pipeline stage did; "inside" returns the fusion attention of each task token."""
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        text = "Your account is suspended. Verify at https://paypa1-secure-login.xyz/verify"
        ws.send_json({"type": "frame", "id": 1, "ts": 0, "image": data_url(), "text_source": "dom", "dom_text": text})
        r = receive(ws, "result")
        tr = r["trace"]
        assert len(tr["change"]["hash"]) == 64 and tr["change"]["ref"] is None and tr["change"]["bits_on"] == 8
        assert set(tr["net"]) == {"activity", "threat"} and abs(sum(tr["net"]["threat"].values()) - 1) < 1e-3
        assert set(tr["fused"]) == set(r["threat"]["probs"])
        assert tr["alert"]["on"] > tr["alert"]["off"] and tr["alert"]["risk"] == r["threat"]["risk"]
        ws.send_json({"type": "inside", "on": True})
        m = receive(ws, "inside")
        rows, cols = m["grid"]
        assert rows * cols > 0 and "".join(m["pieces"]) == text and m["has_text"]
        for t in ("activity", "nsfw", "threat"):
            a = m["tasks"][t]
            assert len(a["visual"]) == rows * cols and len(a["text"]) == len(m["pieces"])
            assert max(a["visual"]) == 1.0 and 0 <= a["share_text"] <= 1
        # the attention read-out re-runs the same weights: its threat distribution is the network's
        assert m["tasks"]["threat"]["probs"] == pytest.approx(r["trace"]["net"]["threat"], abs=2e-3)
        ws.send_json({"type": "frame", "id": 2, "ts": 0, "image": data_url(), "text_source": "dom", "dom_text": text})
        r2 = receive(ws, "result")
        assert not r2["analyzed"] and r2["trace"]["change"]["ref"] == tr["change"]["hash"]
        ws.send_json({"type": "frame", "id": 3, "ts": 0, "image": data_url("#223355", "new screen"), "text_source": "dom", "dom_text": "hello"})
        assert receive(ws, "result")["analyzed"]
        assert receive(ws, "inside")["pieces"] == ["hello"]  # sent after every analysed frame while the view is open
        ws.send_json({"type": "inside", "on": False})


def test_decision_mode_switch(client):
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        ws.send_json({"type": "mode", "decision": "model"})
        assert ws.receive_json() == {"type": "mode", "decision": "model"}
        ws.send_json({"type": "frame", "id": 1, "ts": 0, "image": data_url(), "text_source": "dom",
                      "dom_text": "Your account is suspended. Verify at https://paypa1-secure-login.xyz/verify"})
        r = receive(ws, "result")
        assert r["decision"] == "model"
        # network-only: the verdict is exactly the network's (calibrated) distribution, rule evidence is ignored
        assert r["threat"]["rule_evidence"] and r["threat"]["probs"] == pytest.approx(r["threat"]["model_probs"], abs=2e-3)
        ws.send_json({"type": "mode", "decision": "telepathy"})
        assert receive(ws, "error", "mode")["type"] == "error"


def test_relay_chat_and_mail_between_two_users(client):
    with client.websocket_connect("/ws/net") as a, client.websocket_connect("/ws/net") as b:
        a.send_json({"type": "chat", "to": "x", "text": "hi"})
        assert a.receive_json()["type"] == "error"  # must sign in first
        a.send_json({"type": "join", "name": "Alex Morgan"})
        wa = a.receive_json()
        assert wa["type"] == "welcome" and wa["me"]["email"] == "alex.morgan@aurora.mail"
        assert a.receive_json()["type"] == "presence"
        b.send_json({"type": "join", "name": "Sam Lee"})
        wb = b.receive_json()
        assert {u["handle"] for u in wb["users"]} >= {"alex.morgan", "sam.lee"}
        assert all(u["online"] for u in wb["users"] if u["handle"] in ("alex.morgan", "sam.lee"))
        assert a.receive_json()["type"] == "presence" and b.receive_json()["type"] == "presence"

        a.send_json({"type": "chat", "to": "sam.lee", "text": "Your parcel is on hold, pay at dhl-redelivery.top\u0007",
                     "attachment": {"name": "label.pdf.exe", "size": "88 KB"}})
        got_b, got_a = b.receive_json(), a.receive_json()
        assert got_b == got_a and got_b["type"] == "chat"
        m = got_b["msg"]
        assert m["from"] == "alex.morgan" and m["to"] == "sam.lee" and m["attachment"]["name"] == "label.pdf.exe"
        assert m["text"].endswith(".top")  # control characters are stripped

        b.send_json({"type": "mail", "to": "Alex.Morgan@aurora.mail", "subject": "Re: parcel", "body": "Is this real?\nThanks"})
        mail = a.receive_json()
        assert mail["type"] == "mail" and mail["msg"]["subject"] == "Re: parcel" and "\n" in mail["msg"]["body"]
        assert b.receive_json()["msg"]["id"] == mail["msg"]["id"]

        b.send_json({"type": "typing", "to": "alex.morgan"})
        assert a.receive_json() == {"type": "typing", "from": "sam.lee"}
        b.send_json({"type": "chat", "to": "nobody", "text": "hello"})
        assert b.receive_json()["type"] == "error"

    with client.websocket_connect("/ws/net") as c:  # history survives a reconnect
        c.send_json({"type": "join", "name": "Sam Lee"})
        w = c.receive_json()
        assert [m["kind"] for m in w["history"]][-2:] == ["chat", "mail"]
        assert {u["handle"]: u["online"] for u in w["users"]}["alex.morgan"] is False


def test_relay_rejects_bad_names():
    srv = load_server()
    r = srv.Relay()
    with pytest.raises(ValueError):
        r.join("  \u200b ")
    assert r.join("Zoë  Adébáyọ̀")["handle"] == "zoe.adebayo"
    assert len(r.join("x" * 500)["name"]) == 40


def test_shipped_demo_runs_without_pytorch():
    """The demo's install has no PyTorch: the server must import, analyse, explain and show attention without it."""
    pytest.importorskip("onnxruntime")
    import subprocess
    import textwrap

    model = ROOT / "demo" / "models" / "screenguard_demo.onnx"
    if not model.exists():
        pytest.skip("shipped demo model not present")
    code = textwrap.dedent(f"""
        import sys, importlib.util
        sys.modules["torch"] = None  # any `import torch` now fails
        spec = importlib.util.spec_from_file_location("demo_server", r"{ROOT / 'demo' / 'server.py'}")
        srv = importlib.util.module_from_spec(spec); spec.loader.exec_module(srv)
        from pathlib import Path
        eng = srv.Engine(Path(r"{model}"), ocr="none", nsfw="none", threads=1)
        assert eng.explainer is None and eng.attention is not None and eng.info["explain_method"] == "occlusion"
        s = eng.new_session()
        r = s.process({{"image": {data_url()!r}, "text_source": "dom", "dom_text": "Verify your PayPal account now"}})
        assert r["analyzed"], r
        i = s.inside()
        assert "error" not in i and i["grid"] == [5, 8] and i["pieces"], i
        e = s.explain("threat")
        assert e["method"] == "occlusion" and e["overlay"].startswith("data:image/jpeg"), e.get("error")
        print("ok")
    """)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, encoding="utf-8", errors="replace",
                         timeout=120, cwd=str(ROOT))
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stderr[-2000:]
