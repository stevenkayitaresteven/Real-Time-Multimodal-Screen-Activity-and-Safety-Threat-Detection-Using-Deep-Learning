# ScreenGuard Live Lab

A virtual desktop in your browser, watched in real time by the trained ScreenGuard model.

![ScreenGuard Live Lab: the Aurora desktop with a phishing page open and the ScreenGuard panel raising an alert](../docs/demo/live-phishing.jpg)

**Aurora** is a desktop with nine working apps, one for each activity the model knows. Use it as you would a real computer: browse, watch, chat, write, code and download.

Next to it, the **ScreenGuard** panel streams the desktop's pixels to the real ScreenGuard pipeline. It answers three questions about every changed frame:

| Question | Classes | Where the answer comes from |
|---|---|---|
| **What are you doing?** | web browsing · video streaming · messaging · email · document editing · code editor · terminal · social media · file download | the multimodal network (vision + OCR text, attention fusion) |
| **Is there a cyber-safety threat?** | benign · phishing · scam · malware download · suspicious command | the network fused with rules and a URL look-alike check |
| **Is there NSFW content?** | safe · suggestive · explicit | the NudeNet expert (see [Honest notes](#honest-notes)) |

Nothing is faked. The labels, scores, alerts, OCR text and latencies in the panel are what the model returned for the frame it was sent. The guided tour also shows a step as wrong when the model gets it wrong.

## Run it

```bash
pip install -e ".[demo]"                # fastapi, uvicorn, onnxruntime
sudo apt-get install tesseract-ocr      # OCR (macOS: brew install tesseract)
pip install nudenet                     # optional: enables the NSFW card
python demo/server.py --open            # http://127.0.0.1:8000
```

The server loads `demo/models/screenguard_demo.onnx`, the model adapted to this desktop. Without it, the server falls back to `demo/models/screenguard_base.onnx`, the OCR-fine-tuned model it was adapted from. Run with `--model demo/models/screenguard_base.onnx` to watch the domain shift live. Without Tesseract the server still runs: the page then sends the desktop's own text in place of OCR.

On the welcome screen, choose how the panel sees the desktop:

- **Start live protection** uses tab capture. The browser asks what to share; pick *this tab*. In Chrome and Edge the stream is cut to the desktop element, so the panel and the alerts never appear in the frames. You can also share a window or your whole screen, and ScreenGuard will analyse that instead.
- **Use DOM snapshots** works in any browser and needs no permission. The desktop is redrawn into a canvas a little more than once a second.
- **Guided tour** walks through all nine activities and every threat type, in 19 steps and about 3 minutes.

## What to try

- **Use the apps.** Open a site in Orbit, play a video in Streamly, type in Writer, CodeForge or the Terminal. The activity card follows the window in focus. A chip shows whether the model agrees with the window manager.
- **Scenarios tab.** Load any of the 27 hand-written situations into its app. Examples: a Netflix look-alike email, a PayPal phishing page, a tech-support scam, a crypto "giveaway" livestream, a parcel-SMS phish, a fake video codec, a `.jpg.exe` attachment, a ClickFix fake CAPTCHA, `curl … | sudo bash`.
- **Why?** Opens a Grad-CAM heat map of the screen regions behind the current decision: the threat when one is flagged, otherwise the activity. The server needs the matching `.pt` checkpoint for this.
- **Model tab.** Shows the 144×256 letterboxed image the network actually sees, the OCR text, a per-stage latency breakdown and session statistics.
- **NSFW.** Drop an image file onto the desktop and it opens in Orbit. Suggestive regions are blurred where they are. Explicit content covers the whole window, with a *Show anyway* button.

Nothing the scenarios show is real. Links do not leave the page, downloads are fake, and the terminal only prints. No command is ever executed.

## How it works

```
 browser                                            demo/server.py  (FastAPI, one session per tab)
┌──────────────────────────────┐   JPEG frames    ┌──────────────────────────────────────────────────────┐
│ Aurora desktop  (#desktop)   │ ──── WebSocket ─▶ │ dHash change detector ─▶ Tesseract OCR               │
│   tab capture + restrictTo   │  latest frame     │        │                     │                        │
│   or DOM snapshot            │  wins, ~1.5 fps   │        ▼                     ▼                        │
│                              │                   │  letterbox 144×256     byte tokens (≤1024)            │
│ ScreenGuard panel            │ ◀─── results ──── │        └──▶ multimodal network (ONNX) ◀──┘           │
│   activity · threat · NSFW   │                   │  rules + URL look-alike ─▶ noisy-OR fusion            │
│   alerts · blur shield       │                   │  NudeNet expert (frame + 6 tiles) ─▶ safe/sugg./expl. │
└──────────────────────────────┘                   │  EMA smoothing (α 0.6) ─▶ alert hysteresis            │
                                                   └──────────────────────────────────────────────────────┘
```

The server runs the same `ScreenAnalyzer` as `screenguard monitor`. One frame is in flight at a time. A frame that arrives while the server is busy replaces the waiting one, so the panel always shows the latest screen. Frames are kept in memory for one analysis step and never written to disk.

On 4 CPU cores with nothing else running, a changed frame takes about 0.6–0.8 s end to end. Most of that is Tesseract OCR at about 0.5 s. The NSFW expert takes about 0.1 s and the network under 20 ms. A frame that has not changed is skipped by the change detector within a few milliseconds.

## How well it works

<!-- RESULTS -->

## Honest notes

- **NSFW verdicts come from an expert, not the fused network.** The network has a three-class NSFW head, but training it needs a licensed, ethically sourced dataset that this repository does not ship (see `docs/DATASETS.md`). The head is untrained and its output is never shown. The NSFW card instead uses the pretrained NudeNet 320n detector. It scans the full frame plus a 3×2 grid of tiles and maps the detected regions onto safe/suggestive/explicit (`screenguard/nsfw_expert.py`). Without `nudenet` installed, the card says so instead of guessing. NudeNet is an optional third-party package: review its license and its model weights' terms for your use.
- **Threat decisions are hybrid.** The card shows the network's verdict, the rule evidence and the fused result side by side (*Network ⊕ Rules → Fused*), so you can see which part caught what.
- **Domain shift is real.** The base model was trained on synthetic PIL-drawn screens and misread this desktop until it was adapted to it (table above). On screens unlike both, expect lower accuracy. `docs/EXPERIMENTS.md` has results on the original benchmark.
- **The virtual desktop is a demo.** Its phishing pages, scams and malware are imitations made for testing. They carry no payloads and make no network requests.

## Options

| Server flag | Default | |
|---|---|---|
| `--model PATH` | `demo/models/screenguard_demo.onnx` | any exported ScreenGuard ONNX model |
| `--ocr auto\|tesseract\|none` | `auto` | with `none`, the page sends the desktop's visible text instead |
| `--nsfw auto\|nudenet\|none` | `auto` | |
| `--threads N` | `2` | ONNX Runtime threads |
| `--host`, `--port`, `--open` | `127.0.0.1`, `8000` | |

| URL parameter | |
|---|---|
| `?capture=tab` / `?capture=dom` | start immediately with that capture mode |
| `?text=dom` | send the desktop's DOM text instead of running OCR on the server (faster, but skips the OCR step) |
| `?interval=600` | minimum milliseconds between frames |

## Rebuild the demo model

The demo model is the OCR-fine-tuned model (`configs/finetune_ocr.yaml`) adapted to Chromium renders of this desktop:

```bash
pip install playwright && python -m playwright install chromium
python -m http.server 8765 -d demo/static &
python demo/tools/render_dataset.py --out data/demo/train --n 4000 --seed 1
python demo/tools/render_dataset.py --out data/demo/val   --n 600  --seed 2
python demo/tools/render_dataset.py --out data/demo/test_random  --n 600 --seed 4
python demo/tools/render_dataset.py --out data/demo/test_curated --curated 8 --seed 3
screenguard train --config configs/finetune_demo.yaml
screenguard export --checkpoint runs/demo_finetune/best.pt --out demo/models/screenguard_demo.onnx --no-quantize
python demo/tools/evaluate_demo.py --model demo/models/screenguard_base.onnx demo/models/screenguard_demo.onnx \
    --manifest data/demo/test_curated/manifest.jsonl data/demo/test_random/manifest.jsonl \
    --out demo/models/eval.json --markdown demo/models/eval.md
```

The training scenes are random. Each is a window layout with 0–3 background windows, a random screen size, wallpaper and capture path, and content drawn from `screenguard/data/text_corpus.py` (`demo/tools/scenes.py`). The hand-written scenarios in `demo/static/js/content.js` are never trained on. They are rendered in random layouts as the held-out test set.

## Files

```
demo/
├── server.py              FastAPI server: WebSocket protocol, sessions, Grad-CAM, static files
├── models/                adapted model (ONNX + metadata + PyTorch checkpoint for Grad-CAM) and its evaluation
├── static/
│   ├── index.html
│   ├── js/os.js           window manager, dock, menu bar
│   ├── js/apps/*.js       the nine apps (Orbit, Streamly, Chatter, Mailbox, Writer, CodeForge, Terminal, Circle, Downloads)
│   ├── js/content.js      hand-written scenarios (the held-out test set)
│   ├── js/guard.js        ScreenGuard panel, WebSocket client, alerts, NSFW shield
│   ├── js/capture.js      tab capture (Element/Region Capture) and DOM-snapshot fallback
│   ├── js/tour.js         guided tour
│   ├── js/scene.js        programmatic scenes for rendering training data
│   └── vendor/            Lucide icons (ISC), Inter and JetBrains Mono (OFL), modern-screenshot (MIT)
└── tools/
    ├── scenes.py          random scene generator
    ├── render_dataset.py  Playwright renderer + Tesseract OCR → manifest.jsonl
    └── evaluate_demo.py   single-frame evaluation through the deployed pipeline
```
