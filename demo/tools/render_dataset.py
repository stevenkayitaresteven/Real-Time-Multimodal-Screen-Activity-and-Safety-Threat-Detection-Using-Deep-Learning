"""Render labelled screenshots of the Aurora virtual desktop for domain adaptation and evaluation.

    # 1. serve the page (the demo server or any static server)
    python -m http.server 8765 -d demo/static
    # 2. random training/validation scenes (content from screenguard.data.text_corpus)
    python demo/tools/render_dataset.py --out data/demo/train --n 4000 --seed 1
    python demo/tools/render_dataset.py --out data/demo/val --n 600 --seed 2
    # 3. held-out test: the hand-written scenarios in content.js, in random layouts
    python demo/tools/render_dataset.py --out data/demo/test_curated --curated 8 --seed 3
    # 4. two-person lab scenes for training (typed messages from screenguard.data.message_corpus)
    python demo/tools/render_dataset.py --out data/demo/train_lab --n 4000 --lab-frac 0.88 --user-p 0.5 --seed 11
    # 5. held-out messages of the two-person lab, as received in Chatter and in Mailbox
    python demo/tools/render_dataset.py --out data/demo/test_messages --messages demo/tools/heldout_messages.json --reps 2 --seed 5

Each image is a real Chromium rendering of ``demo/static/index.html?render`` (no panel, no animations), saved the
way the live demo sends frames (JPEG, at most 1440 px wide). A share of the frames is rendered with the in-page DOM
snapshot path used as the capture fallback. The manifest stores the window-manager labels, the DOM text and
the Tesseract OCR text used for training (``ocr_text``).

Needs: ``pip install playwright`` with a Chromium build (``PLAYWRIGHT_BROWSERS_PATH``) and Tesseract.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image  # noqa: E402

from scenes import ACTIVITY_OF, LAB_PEOPLE, WALLPAPERS, clock, lab_prior, lab_scene, random_scene  # noqa: E402

VIEWPORTS = [(1366, 768), (1440, 900), (1536, 864), (1280, 800), (1600, 900), (1920, 1080), (1280, 720), (1680, 1050)]
PANEL = 414  # ScreenGuard panel + gaps in the live demo


def viewport(rng: random.Random):
    """Size of the #desktop element: a laptop/desktop screen minus the panel, or the full width when collapsed."""
    w, h = rng.choice(VIEWPORTS)
    w = int(w * rng.uniform(0.92, 1.0))
    h = int(h * rng.uniform(0.86, 1.0))
    if rng.random() < 0.8:
        w -= PANEL
    return max(800, w - 34), max(560, h - 34)


def lab_person(name: str) -> dict:
    return {"name": name, "email": ".".join(name.lower().split()) + "@aurora.mail"}


def message_specs(rng: random.Random, path: str, sets, reps: int):
    """Held-out messages (demo/tools/heldout_messages.json) as the receiver sees them in the two-person lab."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for set_name in sets:
        for k, item in enumerate(data[set_name]):
            label, text, attachment = (item + [None])[:3]
            for app in ("chat", "mail"):
                for _ in range(reps):
                    me, sender = (lab_person(n) for n in rng.sample(LAB_PEOPLE, 2))
                    words = text.split()
                    bg = rng.sample([a for a in ACTIVITY_OF if a not in ("chat", "mail")], rng.choice([0, 0, 1]))
                    out.append({"message": {"text": text, "attachment": attachment, "label": label, "id": f"{set_name}{k:02d}", "set": set_name},
                                "app": app, "me": me, "sender": sender, "subject": " ".join(words[:7]).rstrip(".,:;!?") if words else "(no subject)",
                                "intro": rng.choice([None, None, "hey! how are you?", "did you get my last message?"]),
                                "notify": rng.random() < 0.3, "wallpaper": rng.choice(WALLPAPERS), "clock": clock(rng), "bg": bg,
                                "bgGeom": [{"x": round(rng.uniform(0, .45), 3), "y": round(rng.uniform(0, .3), 3), "w": round(rng.uniform(.45, .7), 3), "h": round(rng.uniform(.5, .7), 3)} for _ in bg],
                                "geom": {"x": round(rng.uniform(0, .15), 3), "y": round(rng.uniform(0, .06), 3), "w": round(rng.uniform(.7, .95), 3), "h": round(rng.uniform(.75, .96), 3)},
                                "max": rng.random() < 0.25, "size": f"{rng.randint(90, 990)} KB"})
    return out


MESSAGE_JS = """async (s) => {
  const { CHAT, MAIL, SCENARIOS } = await import('./js/content.js');
  const m = s.message;
  const att = m.attachment ? { name: m.attachment, size: s.size } : undefined;
  let state;
  if (s.app === 'chat') {
    const msgs = [];
    if (s.intro) msgs.push({ me: true, text: s.intro, time: '4:02 PM' });
    if (m.text) msgs.push({ me: false, text: m.text, time: '4:05 PM' });
    if (att) msgs.push({ me: false, text: '', attachment: att, time: '4:05 PM' });
    state = { contacts: [{ name: s.sender.name, email: s.sender.email, online: true, messages: msgs }, ...CHAT.contacts], active: 0 };
  } else {
    state = { ...MAIL, account: s.me.email, selected: 0, emails: [{ live: true, from: s.sender.name, addr: s.sender.email, to: s.me.email, subject: s.subject,
      time: '4:05 PM', unread: false, body: m.text.split('\\n'), attachment: att }, ...MAIL.emails] };
  }
  const bgApps = s.bg.map((id, i) => ({ id, state: SCENARIOS.find((x) => x.app === id && x.threat === 'benign').state(), geom: s.bgGeom[i] }));
  const notify = s.notify ? [{ app: s.app, title: s.app === 'chat' ? s.sender.name : `${s.sender.name}: ${s.subject}`, text: m.text || `📎 ${m.attachment}` }] : [];
  await window.SG.scene({ wallpaper: s.wallpaper, clock: s.clock, user: s.me, notify, apps: [...bgApps, { id: s.app, state, geom: s.geom, max: s.max }], focus: s.app });
  return null;
}"""


def curated_specs(rng: random.Random, reps: int):
    """The hand-written scenarios from content.js (held out from training), each in ``reps`` random layouts."""
    out = []
    for rep in range(reps):
        for sid in CURATED_IDS:
            bg = rng.sample([a for a in ACTIVITY_OF if a != CURATED_APP[sid]], rng.choice([0, 1, 2]))  # app ids, never the focused app
            bg_geom = [{"x": round(rng.uniform(0, .45), 3), "y": round(rng.uniform(0, .3), 3), "w": round(rng.uniform(.45, .7), 3), "h": round(rng.uniform(.5, .7), 3)} for _ in bg]
            out.append({"curated": sid, "wallpaper": rng.choice(WALLPAPERS), "clock": clock(rng), "bg": bg, "bgGeom": bg_geom,
                        "geom": {"x": round(rng.uniform(0, .2), 3), "y": round(rng.uniform(0, .08), 3), "w": round(rng.uniform(.62, .95), 3), "h": round(rng.uniform(.7, .96), 3)},
                        "max": rng.random() < 0.25, "videoT": rng.uniform(0, 600)})
    return out


# Scenario id -> app id, read from SCENARIOS in demo/static/js/content.js at runtime so it never drifts.
CURATED_APP = {}
CURATED_IDS = []

CURATED_JS = """async (s) => {
  const { SCENARIOS } = await import('./js/content.js');
  const sc = SCENARIOS.find((x) => x.id === s.curated);
  const sg = window.SG;
  // background windows (app ids) show the benign hand-written scenario of their app
  const bgApps = s.bg.map((id, i) => { const b = SCENARIOS.find((x) => x.app === id && x.threat === 'benign');
    if (!b) throw new Error(`no benign scenario for background app ${id}`);
    return { id, state: b.state(), geom: s.bgGeom[i] }; });
  await sg.scene({ wallpaper: s.wallpaper, clock: s.clock, apps: [...bgApps, { id: sc.app, state: sc.state(), geom: s.geom, max: s.max }], focus: sc.app, videoT: s.videoT });
  return { activity: null, app: sc.app, threat: sc.threat };
}"""

DOM_SNAPSHOT_JS = """async (q) => {
  const lib = await import('./vendor/modern-screenshot.mjs');
  const el = document.getElementById('desktop');
  const c = await lib.domToCanvas(el, { scale: 1, backgroundColor: '#000', timeout: 5000 });
  return c.toDataURL('image/jpeg', q);
}"""


def encode(img: Image.Image, max_w: int = 1440, quality: int = 85) -> bytes:
    img = img.convert("RGB")
    if img.width > max_w:
        img = img.resize((max_w, round(img.height * max_w / img.width)), Image.BILINEAR)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


async def worker(wid, url, jobs, out_dir, records, dom_frac, seed, progress):
    from playwright.async_api import async_playwright

    rng = random.Random(seed * 1000 + wid)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = None
        done = 0
        while True:
            try:
                i, job = jobs.get_nowait()
            except asyncio.QueueEmpty:
                break
            if page is None or done % 150 == 0:
                if page is not None:
                    await page.close()
                page = await browser.new_page(viewport={"width": 1280, "height": 800})
                await page.goto(url)
                await page.wait_for_function("window.__sgReady === true")
                await page.evaluate("document.fonts.ready")
            vw, vh = viewport(rng)
            await page.set_viewport_size({"width": vw, "height": vh})
            if "curated" in job:
                lab = await asyncio.wait_for(page.evaluate(CURATED_JS, job), 60)
                label = {"activity": ACTIVITY_OF[lab["app"]], "threat": lab["threat"], "app": lab["app"], "scenario": job["curated"], "background": job["bg"]}
            elif "message" in job:
                await asyncio.wait_for(page.evaluate(MESSAGE_JS, job), 60)
                m = job["message"]
                label = {"activity": ACTIVITY_OF[job["app"]], "threat": m["label"], "app": job["app"], "scenario": m["id"], "background": job["bg"],
                         "message_set": m["set"], "message": m["text"], "attachment": m["attachment"], "notify": job["notify"]}
            else:
                spec, label = job
                await asyncio.wait_for(page.evaluate("(s) => window.SG.scene(s)", spec), 60)
            await page.wait_for_timeout(60)
            text = await page.evaluate("window.SG.visibleText()")
            capture = "dom" if rng.random() < dom_frac else "screenshot"
            if capture == "dom":
                data = await page.evaluate(DOM_SNAPSHOT_JS, 0.92)
                img = Image.open(io.BytesIO(base64.b64decode(data.split(",", 1)[1])))
            else:
                img = Image.open(io.BytesIO(await page.locator("#desktop").screenshot(type="png")))
            jpg = encode(img, quality=rng.choice([80, 85, 90]))
            name = f"images/{i:06d}.jpg"
            (out_dir / name).write_bytes(jpg)
            w, h = Image.open(io.BytesIO(jpg)).size
            records[i] = {"image": name, "text": text, "url": None, "activity": label["activity"], "threat": label["threat"], "nsfw": None,
                          "device": "desktop", "width": w, "height": h, "capture": capture, "app": label["app"], "background": label.get("background", []),
                          **{k: label[k] for k in ("scenario", "message_set", "message", "attachment", "notify") if k in label}}
            done += 1
            progress[0] += 1
        await browser.close()


def ocr_one(path: str) -> str:
    from screenguard.ocr.engine import build_ocr

    global _OCR
    if "_OCR" not in globals():
        _OCR = build_ocr("tesseract")
    with Image.open(path) as im:
        return _OCR.read(im.convert("RGB")).text


async def render(args):
    out_dir = Path(args.out)
    (out_dir / "images").mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)
    jobs: asyncio.Queue = asyncio.Queue()
    if args.messages:
        specs = message_specs(rng, args.messages, args.sets, args.reps)
    elif args.curated:
        global CURATED_IDS, CURATED_APP
        from playwright.async_api import async_playwright

        async with async_playwright() as p:  # read the scenario list from the page so it never drifts
            b = await p.chromium.launch()
            pg = await b.new_page()
            await pg.goto(args.url)
            await pg.wait_for_function("window.__sgReady === true")
            sc = await pg.evaluate("import('./js/content.js').then((m) => m.SCENARIOS.map((s) => [s.id, s.app]))")
            await b.close()
        CURATED_IDS = [s for s, _ in sc]
        CURATED_APP.update(dict(sc))
        specs = curated_specs(rng, args.curated)
    else:
        if args.real_messages:
            from screenguard.data import message_corpus as mc

            p = {k: float(v) for k, v in (kv.split("=") for kv in args.real_p.split(","))}
            print(f"[render] real messages ({args.real_split} split): {mc.use_real_messages(args.real_messages, p, args.real_split)}, p={p}")
        prior = lab_prior(args.lab_benign)
        specs = [lab_scene(rng, prior=prior) if rng.random() < args.lab_frac else random_scene(rng, user_p=args.user_p) for _ in range(args.n)]
    for i, s in enumerate(specs):
        jobs.put_nowait((i, s))
    records = [None] * len(specs)
    progress = [0]
    t0 = time.time()

    async def report():
        while progress[0] < len(specs):
            await asyncio.sleep(15)
            print(f"[render] {progress[0]}/{len(specs)}  {time.time() - t0:.0f}s", flush=True)

    rep = asyncio.create_task(report())
    outcomes = await asyncio.gather(*[worker(w, args.url, jobs, out_dir, records, args.dom_frac, args.seed, progress) for w in range(args.workers)],
                                    return_exceptions=True)
    rep.cancel()
    errors = [o for o in outcomes if isinstance(o, BaseException)]
    if errors:  # let every worker close its browser first, then fail loudly
        raise errors[0]
    print(f"[render] {len(specs)} frames in {time.time() - t0:.0f}s; running OCR…", flush=True)
    if args.ocr:
        with ProcessPoolExecutor(args.ocr_workers) as ex:
            texts = list(ex.map(ocr_one, [str(out_dir / r["image"]) for r in records], chunksize=8))
        for r, t in zip(records, texts):
            r["ocr_text"] = t
    with open(out_dir / "manifest.jsonl", "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"[render] wrote {out_dir / 'manifest.jsonl'} ({len(records)} records, {time.time() - t0:.0f}s)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=1000, help="number of random scenes")
    ap.add_argument("--curated", type=int, default=0, help="render the hand-written scenarios this many times each instead")
    ap.add_argument("--messages", default=None, help="render held-out messages (JSON, see demo/tools/heldout_messages.json) instead")
    ap.add_argument("--sets", nargs="+", default=["A", "B"], help="message sets to render")
    ap.add_argument("--reps", type=int, default=2, help="layouts per message and app")
    ap.add_argument("--lab-frac", type=float, default=0.0, help="share of scenes that are two-person lab messages (Chatter/Mailbox)")
    ap.add_argument("--user-p", type=float, default=0.0, help="share of other scenes with a signed-in user in the menu bar")
    ap.add_argument("--lab-benign", type=float, default=None, help="benign share of lab scenes (default: scenes.LAB_PRIOR)")
    ap.add_argument("--real-messages", default=None, help="SMS Spam Collection file: mix real messages into lab scenes")
    ap.add_argument("--real-split", default="train", choices=["train", "val", "test"])
    ap.add_argument("--real-p", default="benign=0.45,scam=0.3", help="chance that a message with this label is a real one")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--url", default="http://127.0.0.1:8765/index.html?render=1")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--ocr", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--ocr-workers", type=int, default=4)
    ap.add_argument("--dom-frac", type=float, default=0.2, help="share of frames rendered via the DOM-snapshot capture path")
    asyncio.run(render(ap.parse_args(argv)))


if __name__ == "__main__":
    main()
