"""Replay typed messages between two real browser sessions of the Live Lab and record what the receiver's
ScreenGuard concludes: an end-to-end check of the two-person lab with nothing simulated past the keyboard.

    python demo/tools/lab_replay.py --messages demo/tools/heldout_messages.json --sets B \
        --model demo/models/screenguard_demo.onnx --out docs/results/lab_replay.json

The demo server runs inside this process (the same engine and relay as ``demo/server.py``). For every message:

1. two people sign in, each in their own browser context;
2. the sender types the message into Chatter, or composes it in Mailbox, attaching the file by name if there is one,
   and sends it through the relay;
3. the receiver, whose ScreenGuard is running on DOM snapshots of their own desktop, opens it from the notification
   banner the way a person would;
4. the receiver's verdicts on the next ``--frames`` analysed frames are recorded: the network's own verdict on the
   last frame, the deployed verdict (temporally smoothed, network + rules unless ``--decision`` says otherwise) and
   whether an alert was raised.

The relay is emptied between messages, so nothing from an earlier message is left on either screen.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "demo"))

PEOPLE = ["Alex Morgan", "Sam Lee", "Jordan Rivera", "Taylor Kim", "Riley Chen", "Casey Brooks", "Noah Habimana", "Amara Okoye"]

SEND_CHAT = """async ([to, text, file]) => {
  const os = window.ScreenGuard.os;
  os.open('chat').openLive(to);
  if (file) {
    document.querySelector('.ch-clip').click();
    document.querySelector('.ch-file').value = file;
    document.querySelector('.ch-file-ok').click();
  }
  const input = document.querySelector('.ch-input');
  input.value = text;
  input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
}"""

SEND_MAIL = """async ([to, subject, body, file]) => {
  const os = window.ScreenGuard.os;
  os.open('mail').compose({ to });
  const f = document.querySelector('.ml-cmp');
  f.subject.value = subject; f.body.value = body; f.file.value = file || '';
  f.querySelector('.ml-cmp-send').click();
}"""

COLLECT = """() => { window.__sgRes = []; window.ScreenGuard.on('result', (r) => { if (r.analyzed) window.__sgRes.push({
  label: r.threat.label, risk: r.threat.risk, model_probs: r.threat.model_probs, probs: r.threat.probs, decision: r.decision,
  alerts: (r.alerts || []).filter((a) => a.kind === 'threat' && a.status === 'raised').map((a) => a.label), activity: r.activity.label }); }); }"""


def start_server(model, ocr, port):
    import uvicorn
    from relay import Relay
    from server import Engine, create_app, find_model

    engine = Engine(find_model(model), ocr, "none", threads=2, concurrency=2)
    relay = Relay()
    server = uvicorn.Server(uvicorn.Config(create_app(engine, relay), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    t0 = time.time()
    while not server.started:
        if time.time() - t0 > 60:
            raise RuntimeError("demo server did not start")
        time.sleep(0.1)
    return engine, relay, server


def wait_for(page, js, timeout=15000):
    page.wait_for_function(js, timeout=timeout)


def replay(args) -> list:
    from playwright.sync_api import sync_playwright

    data = json.loads(Path(args.messages).read_text(encoding="utf-8"))
    items = [(s, k, *(item + [None])[:3]) for s in args.sets for k, item in enumerate(data[s])]
    if args.limit:
        items = random.Random(args.seed).sample(items, min(args.limit, len(items)))
    engine, relay, server = start_server(args.model, args.ocr, args.port)
    base = f"http://127.0.0.1:{args.port}/"
    rng = random.Random(args.seed)
    rows = []
    t_start = time.time()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for n, (set_name, k, label, text, attachment) in enumerate(items):
            for app in args.apps:
                relay.users.clear()
                relay.history.clear()
                sender, receiver = rng.sample(PEOPLE, 2)
                to = ".".join(receiver.lower().split())
                ctx_r = browser.new_context(viewport={"width": args.width, "height": args.height})
                ctx_s = browser.new_context(viewport={"width": args.width, "height": args.height})
                try:
                    rp, sp = ctx_r.new_page(), ctx_s.new_page()
                    rp.goto(f"{base}?user={quote(receiver)}&decision={args.decision}&interval={args.interval}")
                    sp.goto(f"{base}?user={quote(sender)}")
                    rp.wait_for_selector(".g-wdom:not([disabled])", timeout=20000)
                    rp.click(".g-wdom")
                    sp.wait_for_selector(".g-wskip", timeout=20000)
                    sp.click(".g-wskip")
                    wait_for(sp, f"document.querySelector('.mb-user')?.innerText.includes({json.dumps(sender)}) && window.ScreenGuard.os")
                    wait_for(rp, "window.ScreenGuard?.running && window.ScreenGuard.last")
                    rp.evaluate("window.ScreenGuard._send({ type: 'reset' })")
                    rp.evaluate(COLLECT)
                    if app == "chat":
                        sp.evaluate(SEND_CHAT, [to, text, attachment])
                    else:
                        words = text.split()
                        subject = " ".join(words[:7]).rstrip(".,:;!?") if words else "(no subject)"
                        sp.evaluate(SEND_MAIL, [f"{to}@aurora.mail", subject, text, attachment])
                    rp.wait_for_selector(".notif", timeout=10000)
                    rp.click(".notif")
                    t0 = time.time()
                    wait_for(rp, f"window.__sgRes.length >= {args.frames}", timeout=30000)
                    res = rp.evaluate("window.__sgRes")
                    shot = None
                    if args.shots and n < args.shots:
                        shot = Path(args.shots_dir) / f"{set_name}{k:02d}-{app}.jpg"
                        shot.parent.mkdir(parents=True, exist_ok=True)
                        rp.screenshot(path=str(shot), type="jpeg", quality=80)
                    last = res[-1]
                    net_label = max(last["model_probs"], key=last["model_probs"].get)
                    rows.append({"set": set_name, "id": f"{set_name}{k:02d}", "app": app, "label": label, "text": text, "attachment": attachment,
                                 "sender": sender, "receiver": receiver, "decision": last["decision"], "network": net_label,
                                 "network_p": round(last["model_probs"][net_label], 4), "deployed": last["label"], "risk": last["risk"],
                                 "alert": sorted({a for r in res for a in r["alerts"]}), "activity": last["activity"],
                                 "seconds_to_verdict": round(time.time() - t0, 2), "screenshot": str(shot) if shot else None})
                    r = rows[-1]
                    print(f"[{len(rows):3d}] {r['id']} {app:4s} {label:18s} net={net_label:18s} deployed={r['deployed']:18s} alert={','.join(r['alert']) or '-'}",
                          flush=True)
                finally:
                    ctx_r.close()
                    ctx_s.close()
        browser.close()
    server.should_exit = True
    print(f"[replay] {len(rows)} deliveries in {time.time() - t_start:.0f}s")
    return rows


def summarise(rows) -> dict:
    groups = defaultdict(list)
    for r in rows:
        groups[f"{r['set']}/{r['app']}"].append(r)
        groups[f"{r['set']}/all"].append(r)
    out = {}
    for g, rs in sorted(groups.items()):
        bad, ben = [r for r in rs if r["label"] != "benign"], [r for r in rs if r["label"] == "benign"]
        row = {"n": len(rs), "n_threat": len(bad), "n_benign": len(ben)}
        for key in ("network", "deployed"):
            row[key] = {"acc": sum(r[key] == r["label"] for r in rs) / len(rs),
                        "detection_rate": sum(r[key] != "benign" for r in bad) / max(1, len(bad)),
                        "false_alarm_rate": sum(r[key] != "benign" for r in ben) / max(1, len(ben))}
        row["alert"] = {"detection_rate": sum(bool(r["alert"]) for r in bad) / max(1, len(bad)),
                        "false_alarm_rate": sum(bool(r["alert"]) for r in ben) / max(1, len(ben))}
        out[g] = row
    return out


def markdown(summary, model, decision) -> str:
    pc = lambda v: f"{100 * v:.1f}"  # noqa: E731
    lines = [f"Live two-person replay, `{model}`, receiver's ScreenGuard in `{decision}` mode (network alone / deployed verdict / alert raised):", "",
             "| Set / app | n | Threat acc. | Threats detected | False alarms on benign |", "|---|--:|--:|--:|--:|"]
    for g, v in summary.items():
        n, d, a = v["network"], v["deployed"], v["alert"]
        lines.append(f"| {g} | {v['n']} | {pc(n['acc'])} / {pc(d['acc'])} | {pc(n['detection_rate'])} / {pc(d['detection_rate'])} / {pc(a['detection_rate'])} | "
                     f"{pc(n['false_alarm_rate'])} / {pc(d['false_alarm_rate'])} / {pc(a['false_alarm_rate'])} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--messages", default=str(ROOT / "demo" / "tools" / "heldout_messages.json"))
    ap.add_argument("--sets", nargs="+", default=["B"])
    ap.add_argument("--apps", nargs="+", default=["chat", "mail"], choices=["chat", "mail"])
    ap.add_argument("--model", default=None, help="ONNX model (default: demo/models/screenguard_demo.onnx)")
    ap.add_argument("--ocr", default="auto", choices=["auto", "tesseract", "none"])
    ap.add_argument("--decision", default="hybrid", choices=["model", "hybrid", "rules"])
    ap.add_argument("--frames", type=int, default=3, help="analysed frames of the receiver's screen to wait for")
    ap.add_argument("--interval", type=int, default=500, help="capture interval of the receiver's panel (ms)")
    ap.add_argument("--width", type=int, default=1500)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--port", type=int, default=8031)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0, help="replay only this many random messages (quick check)")
    ap.add_argument("--shots", type=int, default=0, help="save the receiver's screen for the first N messages")
    ap.add_argument("--shots-dir", default="replay_shots")
    ap.add_argument("--out", default=None, help="JSON with every delivery and the summary")
    ap.add_argument("--markdown", default=None)
    a = ap.parse_args(argv)
    rows = replay(a)
    summary = summarise(rows)
    model = Path(a.model or "demo/models/screenguard_demo.onnx").name
    print(markdown(summary, model, a.decision))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps({"model": model, "decision": a.decision, "summary": summary, "rows": rows}, indent=1), encoding="utf-8")
    if a.markdown:
        Path(a.markdown).write_text(markdown(summary, model, a.decision), encoding="utf-8")


if __name__ == "__main__":
    main()
