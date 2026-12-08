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

**Watch it:** [2-minute walkthrough video](../docs/demo/screenguard-live-lab.mp4). It shows tab capture, the full guided tour, a Grad-CAM explanation and the Model tab, recorded live on a 4-core CPU. It was recorded with the earlier desktop-adapted model, before the two-person lab and the *How it works* strip existed.

| | |
|---|---|
| ![Tech-support scam: the scam verdict with the evidence the rules and the URL check found](../docs/demo/live-scam.jpg) | ![Grad-CAM for the "curl … \| sudo bash" verdict](../docs/demo/gradcam.jpg) |
| A tech-support scam: the network, the rules and the URL check agree, and the panel lists their evidence. | **Why?** Grad-CAM over the vision branch, with the OCR words the model read. |
| ![Model tab: the letterboxed network input, the OCR text and the per-stage latency](../docs/demo/model-tab.jpg) | ![End of the guided tour: activity right in 19 of 19 steps, threat in 17 of 19](../docs/demo/tour-done.jpg) |
| **Model tab:** what the network sees and reads, and where the 0.5–0.8 s per frame goes. | The end of the tour in the video's run, with the desktop-adapted model. It reports its own score and lists the steps it got wrong. The shipped model scores 19 of 19 and 14 of 19 (see [Presenting it](#presenting-it)). |

## Run it

Two commands on any computer: one installs, one starts. Run them in a terminal, in the project folder. On Windows you can also double-click the two files.

**Windows** (Command Prompt or PowerShell)

```bat
demo\install.bat
demo\start.bat
```

**macOS and Linux** (Terminal)

```bash
sh demo/install.sh
sh demo/start.sh
```

The first install downloads about 150 MB. With NudeNet's optional NSFW detector it is about 220 MB. PyTorch is not needed: the network runs with ONNX Runtime. Both shortcuts run two Python scripts, which also work on their own: `python demo/install.py`, then `python demo/start.py`.

**What the installer does.** It is safe to run again, and it reuses whatever is already installed.

1. **Python.** It picks a 64-bit Python that has ready-made packages for your computer (see the table below). If the Python you ran it with is not one, it looks for another. If there is none, it offers to install Python 3.12 (winget on Windows, Homebrew on macOS).
2. **A private environment.** It makes a virtual environment, so the system Python is never changed. On Windows it goes in `%USERPROFILE%\.screenguard\venv`, a short path, because Windows limits paths to 260 characters. On macOS and Linux it goes in `demo/.venv`.
3. **The demo's packages.** It installs the packages in `demo/requirements.txt` (ONNX Runtime, FastAPI, Uvicorn, NumPy, Pillow). It also installs NudeNet if it can. Without NudeNet, the demo has no NSFW detection.
4. **Tesseract OCR.** It looks for Tesseract where it is usually installed. If it is missing, the installer asks, then installs it with winget on Windows, Homebrew on macOS, or apt, dnf, pacman or zypper on Linux (through `sudo`, which asks for your password). Without Tesseract the demo still runs, but it reads the page's own text instead of reading the pixels.
5. **A self-test.** It runs every part once with the shipped model and prints a report:

```
  Model          OK    screenguard_demo.onnx on ONNX Runtime 1.32.0, 9 ms per frame
  Test message   OK    network: phishing 99% (a phishing message, so a threat is expected)
  OCR            OK    Tesseract at /usr/bin/tesseract: read 23 words in 226 ms
  NSFW expert    OK    nudenet-320n
  Inside the AI  OK    attention read-out on ONNX Runtime
  Why?           OK    occlusion map on ONNX Runtime
```

Installer options: `--yes` answers yes to every question, `--no-tesseract`, `--no-nsfw`, `--with-torch` adds PyTorch so that *Why?* uses Grad-CAM, `--python PATH` chooses the Python, and `--check` runs the self-test only.

**What the start script does.** It starts the server on http://127.0.0.1:8000, or on the next free port if 8000 is taken. It waits until the server answers, then opens the page in Chrome or Edge, or in the default browser if neither is installed. Stop it with Ctrl+C. Any option goes on to the server, for example `demo\start.bat --model demo/models/screenguard_desktop.onnx` or `sh demo/start.sh --host 0.0.0.0`.

**Where it runs.** For every combination below, the packages were resolved on PyPI. Each one has ready-made packages, so nothing is compiled. The demo itself was run on Linux with Python 3.11, 3.12 and 3.13, and with the oldest package versions that Python 3.9 and Intel Macs receive (ONNX Runtime 1.19 and 1.23).

| | Python 3.9 | 3.10 | 3.11 | 3.12 | 3.13 | 3.14 |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| Windows, Intel/AMD (x64) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Windows on ARM | – | – | ✓ | ✓ | ✓ | ✓ |
| macOS, Apple silicon | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| macOS, Intel | ✓ | ✓ | ✓ | ✓ | ✓ | – |
| Linux x86-64 and ARM64 (glibc) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

The installer knows these limits and picks a matching Python itself. The browser should be Chrome, Edge or another Chromium browser. Other browsers fall back to DOM snapshots.

**If something goes wrong**

- **"Python was not found" on Windows.** Install 64-bit Python 3.12 from [python.org](https://www.python.org/downloads/windows/) and tick *Add python.exe to PATH*. Or run `winget install -e --id Python.Python.3.12`. Then open a new terminal and run `demo\install.bat` again.
- **Ubuntu or Debian says `ensurepip is not available`.** The installer works around this by downloading pip. If that is blocked too, run `sudo apt install python3-venv` and run the installer again.
- **Packages fail to download.** Check the internet connection, and the proxy settings on a company network (pip reads `HTTPS_PROXY`). On a Python newer than those in the table, install Python 3.12 and run `python demo/install.py --python <path to python3.12>`.
- **Tesseract is installed but not found.** Open a new terminal. If it is still not found, set `TESSERACT_CMD` to the full path of `tesseract` (`tesseract.exe` on Windows) before starting.
- **Files are missing after unzipping on Windows.** A long folder path can pass Windows' 260-character limit, so some files are not extracted. Move the project to a short path such as `C:\ScreenGuard` and unzip it again.
- **The page stays on "connecting".** Use the address that the start script printed. The port may not be 8000.
- **Start over.** Delete the environment folder (`%USERPROFILE%\.screenguard\venv` or `demo/.venv`) and run the installer again.

The server loads `demo/models/screenguard_demo.onnx`. That model was adapted to this desktop, then fine-tuned on chat and email messages so that it can judge what people send each other in the two-person lab. Two earlier models are kept for comparison:

- `--model demo/models/screenguard_desktop.onnx` runs the model adapted to this desktop only. It is the better choice for the guided tour.
- `--model demo/models/screenguard_base.onnx` runs the research model, trained only on synthetic screens. Use it to watch the domain shift live.

Without Tesseract the server still runs: the page then sends the desktop's own text in place of OCR.

On the welcome screen, choose how the panel sees the desktop:

- **Start live protection** uses tab capture. The browser asks what to share; pick *this tab*. In Chrome and Edge the stream is cut to the desktop element, so the panel and the alerts never appear in the frames. You can also share a window or your whole screen, and ScreenGuard will analyse that instead.
- **Use DOM snapshots** works in any browser and needs no permission. The desktop is redrawn into a canvas a little more than once a second.
- **Guided tour** walks through all nine activities and every threat type, in 19 steps and about 2 minutes.

## What to try

- **Use the apps.** Open a site in Orbit, play a video in Streamly, type in Writer, CodeForge or the Terminal. The activity card follows the window in focus. A chip shows whether the model agrees with the window manager.
- **Scenarios tab.** Load any of the 27 hand-written situations into its app. Examples: a Netflix look-alike email, a PayPal phishing page, a tech-support scam, a crypto "giveaway" livestream, a parcel-SMS phish, a fake video codec, a `.jpg.exe` attachment, a ClickFix fake CAPTCHA, `curl … | sudo bash`.
- **Why?** Opens a heat map of the screen regions behind the current decision: the threat when one is flagged, otherwise the activity. With the standard install it is an occlusion map. The network runs once more for each of the 40 screen tiles with that tile hidden, and warm tiles are the ones whose hiding lowered its confidence most. The words below are those whose removal lowered it most. With PyTorch and the model's `.pt` checkpoint (`install --with-torch`), it is Grad-CAM instead.
- **Model tab.** Shows the 144×256 letterboxed image the network actually sees, the OCR text, a per-stage latency breakdown and session statistics.
- **NSFW.** Drop an image file onto the desktop and it opens in Orbit. Suggestive regions are blurred where they are. Explicit content covers the whole window, with a *Show anyway* button.

Nothing the scenarios show is real. Links do not leave the page, downloads are fake, and the terminal only prints. No command is ever executed.

## Two people, two screens

Chatter and Mailbox are real messaging apps. What one person types arrives on another person's desktop, through the demo server. Each person has their own desktop and their own ScreenGuard. Each ScreenGuard judges only what is on its own screen: it reads the pixels with OCR and never receives the message from the server.

![Two people in the lab: Sam (left) sends Alex (right) a password lure in Chatter, and both ScreenGuards flag it as phishing](../docs/demo/two-people.jpg)

**Try it on one computer:**

1. On the welcome screen, enter a name under *Sign in to Chatter & Mailbox as* and start protection.
2. Click **Add a second person**. A new tab opens a second desktop, signed in under another name. Put the two windows side by side.
3. In the *Two-person lab* card, click the chat or mail icon next to the other person. Type a message, attach a file by name if you like, and send it. You can also send one of the example messages under the card.
4. In the other window, the message arrives with a notification. Open it, and that person's ScreenGuard analyses it from the screen.

**Across computers:** start the server with `--host 0.0.0.0`, then open `http://<this computer's address>:8000` on another computer on the same network. Everyone who signs in can message everyone else. People are addressed as `first.last@aurora.mail`. Their messages stay in the server's memory and are gone when it stops.

**Is it really the network?** The threat card answers this in three ways:

- **Verdict from: Network · Hybrid · Rules.** *Network* shows the trained network's own verdict, with no rules. *Rules* shows the hand-written rules and the URL check alone. *Hybrid*, the default, fuses the two. Switch to *Network* and send a message: the verdict you see is the network's.
- **Network ⊕ Rules → Fused.** Both sources are always shown side by side. When the network flags a message on its own, the card says *Caught by the trained network alone: no rule fired*. When the two disagree, it says so.
- **What the network read.** For a flagged message, the card highlights the words that pushed the network towards its verdict. This is occlusion attribution on the OCR text: each line and word is removed in turn, the network is run again, and the drop in the threat's log-odds is measured. The rules play no part in it.

## See every step: "How it works" and "Inside the AI"

![The "How it works" strip under the desktop: one card per pipeline step for the frame on Alex's screen, from the captured picture to the phishing alarm](../docs/demo/how-it-works.jpg)

The **How it works** strip under the desktop follows the pipeline for every frame, one card per step:

| Card | Pipeline step | What the card shows |
|---|---|---|
| 1 · Take a picture | screen frame | the captured frame and its size |
| 2 · Anything new? | change test (dHash) | the 16×16 fingerprints of the last analysed frame and of this one, with the changed bits in amber. When the screen has not changed, steps 3–5 are skipped and the last answer is reused. The card counts how often that happens. |
| 3 · Read the words | OCR (Tesseract) | the start of the text Tesseract read, and its length |
| 4 · AI looks and reads | ScreenThreatNet | the network's top activity and threat, before any rule |
| 5 · Check the links | rules + URL look-alike check, noisy-OR | the evidence the rules found and how it combines with the network, e.g. *AI 100% + checks 30% → risk 100%* |
| 6 · Raise the alarm? | EMA smoothing + hysteresis | the smoothed risk of recent frames against the 70% alarm line, and the alarm state. The alarm rings after 2 risky looks in a row and stops after 3 safe ones. |

Each card shows its step's measured time, and the header shows the total for the current screen. A plain-English sentence in the header says what the latest step did. **Slow motion** plays the steps one at a time, about a second apart, so an audience can follow them. The arrow next to the strip's title collapses it to a row of small pills. `?how=1` opens it at start, and the page remembers the choice.

The open strip takes space from the desktop, but the network still gets the same picture. The desktop keeps its full layout size and is only scaled down on screen, and DOM snapshots are taken at the layout size. Without this, the smaller desktop changed what the network saw, and it missed a phishing lure it otherwise caught.

![Inside the AI: where the network looked and what it read to answer "Is anything dangerous?"](../docs/demo/inside-the-ai.jpg)

**See inside the AI**, on card 4, opens the network for the current screen. Its four parts follow the architecture:

1. **It looks.** The screen, shrunk to 256×144 and cut into the 40 tiles that become the vision encoder's 40 tokens. Bright tiles are where the chosen question looked.
2. **It reads.** The OCR text, cut into the 8-letter pieces that become the byte encoder's text tokens (up to 128). Bright pieces are what the question read most.
3. **It weighs both.** How the question split its attention between the words and the picture in the fusion Transformer, and the pieces it read most.
4. **It answers.** The probabilities from that question's head.

The tabs switch between the three questions. Each one has its own query token in the fusion layers. Brightness is that token's attention in the last fusion layer, averaged over its 4 heads. It shows where the network looked, which is not a complete explanation of why. The NSFW head is untrained (see [Honest notes](#honest-notes)), so its tab says that NudeNet decides instead. *Live* follows the screen and *Frozen* keeps the current frame. The server reads the attention from `demo/models/<model>.attn.onnx`: the same network exported with the last layer's attention as an extra output (`screenguard/explain/attention.py`). It runs with ONNX Runtime, so PyTorch is not needed. Its numbers match the PyTorch model within 10⁻⁶ (`tests/test_attention.py`).

## Presenting it

A path through the demo that shows each box of the architecture, for an audience that has never seen a neural network. It takes about five minutes. Rehearse it once on the computer you will present with.

**Before you start**

- **Restart the server just before you present** (Ctrl+C, then the start command again). It remembers everyone who has signed in since it started, and each of them is listed in Chatter. A long list of names is extra text on the screen, and it made the network less sure about messages in rehearsal.
- **Use a 1080p screen with the browser in full screen (F11).** The network was adapted to desktops of that size. On smaller windows it reads this desktop less reliably (see [Honest notes](#honest-notes)).
- **Use DOM snapshots.** Open one window per person, side by side or on two computers:
  `http://127.0.0.1:8000/?user=Alex%20Morgan&capture=dom&how=1` and the same with `user=Sam%20Lee`. Use the port that the start script printed.
  Tab capture also works, but with the strip open the browser captures the desktop at its smaller on-screen size, which gives OCR less to read.

**The script**

1. **The pipeline.** On Alex's screen, with Orbit on the news site, turn on **Slow motion** and let the strip play once: take a picture, anything new?, read the words, the AI, check the links, raise the alarm? Then point at card 2. When nothing on the screen changes, steps 3–5 are skipped, and the card counts how often that happens.
2. **A message arrives.** From Sam's window, send Alex the *Normal message* from the examples under the *Two-person lab* card, and let Alex reply. The alarm stays off. While the notification pops up, a single frame can still look risky. If that happens, card 6 shows *Watching · 1 of 2*: the alarm needs two risky looks in a row, and this is what the hysteresis step is for.
3. **A threat arrives.** From Sam's window, send the *Code request* example. On Alex's screen, the threat card turns red, card 5 shows how the network and the rules combine, and card 6 raises the alarm.
4. **The network.** Click **See inside the AI** on card 4, and choose *Is anything dangerous?*. Show the tiles it looked at and the words it read. Then show how much it relied on the words compared with the picture, and what it answered.
5. **It is trained, not rules.** Close the view and switch *Verdict from* on the threat card to **Network**. The rules are now off, and the verdict comes from the network alone. *What the network read* highlights the words that changed its answer most when they were removed.
6. **The other threats.** Send the *Gift card prize*, the *Paste-this command*, or an email with an attachment named `party_photos.jpg.exe`.

**What was rehearsed, and what can still go wrong**

In rehearsal (two people, 1920×1080, DOM snapshots), the alarm rang for the code request 3 times out of 3. It also rang for the gift card, the command and the `.jpg.exe` email, each sent once. None of 18 ordinary messages raised the alarm. One more experiment, with the message window maximised, gave one false alarm in 6 ordinary messages: Alex's reply *Yes! I'll bring my laptop and the notes.* was flagged as malware. Two cautions:

- **The examples were chosen to work.** The code request is close to one of the training templates. It shows what the network learned, not how well it generalises. The earlier example, a password-expiry lure, rang the alarm in only 3 of 6 chats and was missed by email. For how well the model generalises, quote the test results in [How well it works](#how-well-it-works): it detects 80% of threats in typed messages it has never seen, and it flags about a third of ordinary ones.
- **Unscripted messages can be misjudged.** If the audience suggests a message, a false alarm or a miss can happen. Say so: it is a real model with a measured error rate, and the strip shows exactly which step decided.

The guided tour is a longer, scripted alternative. With the shipped model it names every activity correctly, but it flags 4 of its 9 ordinary screens as threats: the family chat, the inbox, the code editor and the downloads folder. It also misses `curl … | sudo bash` in the terminal. The desktop model does better on the tour. To present the tour with it, start a second server with `demo\start.bat --model demo/models/screenguard_desktop.onnx` (macOS and Linux: `sh demo/start.sh --model demo/models/screenguard_desktop.onnx`). It takes the next free port, usually 8001, and opens it.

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

Each number comes from single frames sent through the deployed pipeline: Tesseract OCR, the network, then rules and fusion. No test screen was trained on. The script is `demo/tools/evaluate_demo.py`. The full results, with per-scenario and per-app tables and the notes on how the model was chosen, are in `demo/models/eval.json` and `demo/models/eval.md`.

Three models are compared:

- **base**: the research model, trained on synthetic screens only.
- **desktop**: base adapted to this desktop's look (the demo model until the two-person lab).
- **shipped** (`screenguard_demo.onnx`): desktop, fine-tuned further on chat and email messages between people. These messages come from a template generator and from real SMS messages (the training split of the SMS Spam Collection).

The test sets:

- **Typed messages, set B** (240 screens): messages written by hand, each open in Chatter or Mailbox. They were frozen before the training text was written and never consulted while writing it.
- **Real SMS** (400 screens): the held-out test split of the SMS Spam Collection, shown in the chat and mail apps.
- **Random desktop scenes** (600 screens): fresh scenes from the desktop scene generator, with a seed not used in training.
- **Original benchmark** (300 screens): the project's high-resolution synthetic test set. It checks that the original domain still works.
- **Validation sets, used to choose the model:** typed-message set A (112 screens), and the 27 hand-written desktop scenarios of `content.js`, each rendered in 8 random layouts (216 screens). Read their numbers as validation, not as blind tests.

All values are percentages. *Detected* is the share of threat screens flagged as any threat. *False alarms* is the share of benign screens flagged as any threat. Both are for the verdict the panel shows (network ⊕ rules).

| Test set | desktop: detected | desktop: false alarms | **shipped: detected** | **shipped: false alarms** |
|---|--:|--:|--:|--:|
| Typed messages, set B | 69.1 | 32.7 | **80.1** | 33.7 |
| Real SMS | 44.4 | 24.6 | **58.8** | **20.4** |
| Random desktop scenes | 90.8 | 1.4 | **94.1** | **0.8** |
| Original benchmark | 99.1 | 0.5 | **100.0** | 0.5 |
| *Typed messages, set A (validation)* | 77.9 | 25.0 | 92.6 | 11.4 |
| *Hand-written scenarios (validation)* | 95.6 | 13.8 | 97.1 | 27.5 |

The shipped model catches more threats in messages, but it is far from perfect:

- **It false-alarms on ordinary messages.** About one benign message in three in set B is flagged, by both models. On the validation set A, the shipped model flags one in nine.
- **It false-alarms more on benign desktop scenes than the desktop model**: 27.5% against 13.8% on the hand-written scenarios. Most of these are a family chat, an inbox, a code editor and a downloads folder. For example, it flags *Good. Call me after your presentation tomorrow* in the family chat as phishing.
- **It misses 4 in 10 spam messages from the SMS test split.**

**How it was chosen.** A selection rule was written down before any candidate was evaluated: ship a candidate if, on set A and the hand-written scenarios, it detects at least as much as the desktop model and false-alarms at most 5 points more. This model failed the rule on the hand-written scenarios. A third candidate, with its text encoder frozen, passed it. But that candidate barely improved message detection, the purpose of the retraining, and it was worse than this model on set A and on every lab validation set. This model was shipped instead. The decision used validation data only. Set B and the SMS test split were evaluated once, after the decision.

### Earlier round: adapting to this desktop

The desktop model was adapted from base on random scenes of this desktop. The table compares the two.

All values are percentages. *Deployed* is the threat verdict the panel shows (network ⊕ rules). *False alarms* is the share of benign screens flagged as any threat. *Detected* is the share of threat screens flagged as any threat.

| Test set | Model | Activity acc. | Threat acc. (deployed) | False alarms | Detected |
|---|---|--:|--:|--:|--:|
| Hand-written scenarios | base | 71.3 | 87.0 | 18.8 | 95.6 |
| | **desktop** | **92.1** | **91.2** | **13.8** | 95.6 |
| Random desktop scenes | base | 74.8 | 94.7 | 0.8 | 89.1 |
| | **desktop** | **97.0** | **95.3** | 1.4 | **90.8** |
| Original benchmark | base | 100.0 | 99.7 | 0.5 | 100.0 |
| | **desktop** | 100.0 | 99.3 | 0.5 | 99.1 |

The base model already read threats well, because most of a threat's evidence is in the text. It did not know what this desktop's windows look like, so it often named the wrong activity. For example, it read the news site as video streaming and the PayPal look-alike as a terminal. Adapting the vision side fixed most of that and kept the original benchmark intact.

**Where the desktop model was still wrong** (hand-written scenarios, out of 8 layouts each):

- **Activity.** The search results page is read as document editing 7 times: it is a white page of text blocks. The fake PayPal page gets the wrong activity 5 times, but its threat is caught every time.
- **False alarms.**
  - The family chat is flagged 5 times, 3 of them as phishing. The guided tour can show the same mistake live, with either model.
  - The terminal running `git status` and `pytest` is flagged 3 times.
  - The Downloads folder with a signed Python installer (`.exe`) is flagged as malware 2 times.
- **Misses or wrong threat type.**
  - The Netflix look-alike email: 2 times.
  - `curl … | sudo bash` in the terminal: 2 times.
  - The `.jpg.exe` chat attachment: 2 times.
  - The `.pdf.exe` invoice: once.

  These misses mostly come from OCR. Small UI fonts give Tesseract trouble: in the attachment's frames it read `IMG_2291,jpg.exe`, `pg.exe` or nothing at all ([this miss in the tour](../docs/demo/live-attachment-miss.jpg)). The double-extension rule now also accepts a comma in place of the first dot. That change came from these frames, and it changed no number above.

**How the desktop model was chosen.** Read this before quoting its numbers.

1. The first adaptation fine-tuned all weights. On the hand-written scenarios it reached 99.5% activity accuracy, but 32.5% false alarms. On random scenes it did slightly better than the final model: 99.7% activity, 96.7% threat accuracy.
2. Its errors showed that the text encoder had latched onto quirks of the generated training text. A plain `git status`/`pytest` terminal was flagged in every layout, 7 times as a scam. The domain gap is visual, so the final model keeps the text encoder frozen and adapts only vision, fusion and the heads (`train.freeze: [text]` in `configs/finetune_demo.yaml`). That trades 7 points of activity accuracy for less than half the false alarms.
3. Analysing those errors also showed a labelling mistake in the test set. The "benign" inbox and chat list still listed the phishing, scam and `.exe` items from the threat scenarios. They were removed, and every number above uses the corrected scenarios.

Because of steps 2 and 3, the choice between the two models was made after looking at the hand-written scenarios. Treat them as a validation set rather than a blind test. The random-scene test set played no part in that choice.

## Honest notes

- **NSFW verdicts come from an expert, not the fused network.** The network has a three-class NSFW head, but training it needs a licensed, ethically sourced dataset that this repository does not ship (see `docs/DATASETS.md`). The head is untrained and its output is never shown. The NSFW card instead uses the pretrained NudeNet 320n detector. It scans the full frame plus a 3×2 grid of tiles and maps the detected regions onto safe/suggestive/explicit (`screenguard/nsfw_expert.py`). Without `nudenet` installed, the card says so instead of guessing. NudeNet is an optional third-party package: review its license and its model weights' terms for your use.
- **Threat decisions are hybrid.** The card shows the network's verdict, the rule evidence and the fused result side by side (*Network ⊕ Rules → Fused*), so you can see which part caught what.
- **Domain shift is real.** The base model was trained on synthetic PIL-drawn screens and misread this desktop until it was adapted to it (tables above). On screens unlike both, expect lower accuracy. `docs/EXPERIMENTS.md` has results on the original benchmark.
- **Screen size matters.** The network was adapted to desktop sizes like those of a 1080p browser window. On the phishing lure in the lab, its own phishing probability was 0.98 at 1920×1080, 0.88 at 1280×800 and 0.46 at 1366×768.
- **The virtual desktop is a demo.** Its phishing pages, scams and malware are imitations made for testing. They carry no payloads and make no network requests.

## Options

| Server flag | Default | |
|---|---|---|
| `--model PATH` | `demo/models/screenguard_demo.onnx` | any exported ScreenGuard ONNX model |
| `--ocr auto\|tesseract\|none` | `auto` | with `none`, the page sends the desktop's visible text instead |
| `--nsfw auto\|nudenet\|none` | `auto` | |
| `--threads N` | `2` | ONNX Runtime threads per frame |
| `--concurrency N` | `2` | frames analysed at the same time across all signed-in people |
| `--host`, `--port`, `--open` | `127.0.0.1`, `8000` | `--host 0.0.0.0` lets other computers on your network join the lab; a busy port is skipped |
| `--check` | | run every part once on a test screen, print a report and exit |

| URL parameter | |
|---|---|
| `?capture=tab` / `?capture=dom` | start immediately with that capture mode |
| `?text=dom` | send the desktop's DOM text instead of running OCR on the server (faster, but skips the OCR step) |
| `?interval=600` | minimum milliseconds between frames |
| `?user=Sam%20Lee` | sign in to Chatter and Mailbox under this name (each browser window is one person) |
| `?decision=model` / `hybrid` / `rules` | where the threat verdict comes from (also the *Verdict from* switch on the threat card) |
| `?how=1` / `?how=0` | open or collapse the *How it works* strip at start |

## Rebuild the demo model

The shipped model is built in two steps from the OCR-fine-tuned model (`configs/finetune_ocr.yaml`). The first step adapts it to Chromium renders of this desktop and gives the desktop model:

```bash
pip install playwright && python -m playwright install chromium
python -m http.server 8765 -d demo/static &
python demo/tools/render_dataset.py --out data/demo/train --n 4000 --seed 1
python demo/tools/render_dataset.py --out data/demo/val   --n 600  --seed 2
python demo/tools/render_dataset.py --out data/demo/test_random  --n 600 --seed 4
python demo/tools/render_dataset.py --out data/demo/test_curated --curated 8 --seed 3
# also needs the synthetic sets used by configs/finetune_ocr.yaml (see docs/EXPERIMENTS.md)
# and runs/ocr_finetune/best.pt to start from
screenguard train --config configs/finetune_demo.yaml
cp runs/demo_finetune/best.pt demo/models/screenguard_desktop.pt   # optional: Grad-CAM with PyTorch
screenguard export --checkpoint runs/demo_finetune/best.pt --out demo/models/screenguard_desktop.onnx --no-quantize
# the export also writes screenguard_desktop.attn.onnx, which "Inside the AI" reads
```

The training scenes are random. Each is a window layout with 0–3 background windows, a random screen size, wallpaper and capture path, and content drawn from `screenguard/data/text_corpus.py` (`demo/tools/scenes.py`). The hand-written scenarios in `demo/static/js/content.js` are never trained on. They are rendered in random layouts for evaluation. They were the test set of this step and became a validation set in the next one.

The message step (`configs/finetune_messages.yaml`) continues from that model with lab scenes: a person's message open in Chatter or Mailbox. The messages come from `screenguard/data/message_corpus.py` and from the SMS Spam Collection:

```bash
# the SMS Spam Collection (Almeida, Gómez Hidalgo & Yamakami 2011; UCI ML Repository, CC BY 4.0) as label<TAB>text
mkdir -p data/external/sms_spam   # put sms.tsv here
SMS=data/external/sms_spam/sms.tsv
python demo/tools/render_dataset.py --out data/demo/train_lab --n 4000 --lab-frac 0.88 --user-p 0.5 --seed 11
python demo/tools/render_dataset.py --out data/demo/val_lab   --n 600  --lab-frac 0.88 --user-p 0.5 --seed 12
python demo/tools/render_dataset.py --out data/demo/train_lab_real --n 4000 --lab-frac 0.9 --user-p 0.5 --lab-benign 0.55 \
    --real-messages $SMS --real-split train --real-p benign=0.5,scam=0.3 --seed 21
python demo/tools/render_dataset.py --out data/demo/val_lab_real   --n 600  --lab-frac 0.9 --user-p 0.5 --lab-benign 0.55 \
    --real-messages $SMS --real-split val --real-p benign=0.5,scam=0.3 --seed 22
# held-out messages: sets A and B, and 200 messages from the SMS collection's test split
python demo/tools/render_dataset.py --out data/demo/test_messages --messages demo/tools/heldout_messages.json --reps 2 --seed 5
python -m screenguard.data.message_corpus --sms $SMS --heldout data/external/sms_spam/heldout_sms.json --n-ham 120 --n-spam 80
python demo/tools/render_dataset.py --out data/demo/test_sms --messages data/external/sms_spam/heldout_sms.json --sets SMS --reps 1 --seed 23
screenguard train --config configs/finetune_messages.yaml
```

Export it as the shipped model and evaluate all three:

```bash
cp runs/messages_finetune/best.pt demo/models/screenguard_demo.pt
screenguard export --checkpoint runs/messages_finetune/best.pt --out demo/models/screenguard_demo.onnx --no-quantize
python demo/tools/evaluate_demo.py \
    --model demo/models/screenguard_base.onnx demo/models/screenguard_desktop.onnx demo/models/screenguard_demo.onnx \
    --manifest data/demo/test_messages/manifest.jsonl data/demo/test_sms/manifest.jsonl \
               data/demo/test_curated/manifest.jsonl data/demo/test_random/manifest.jsonl \
               data/synth/test_hires/manifest_ocr.jsonl \
    --out demo/models/eval.json --markdown demo/models/eval.md
```

`demo/models/eval.md` adds a hand-written preamble on model selection above the generated tables. `demo/tools/lab_replay.py` replays the held-out messages live between two browser sessions.

## Files

```
demo/
├── install.py             installer: Python check, private environment, packages, Tesseract, self-test (standard library only)
├── start.py               starts the server on a free port and opens Chrome or Edge
├── install.bat, start.bat Windows shortcuts for the two scripts (find or install Python first)
├── install.sh, start.sh   macOS and Linux shortcuts
├── requirements.txt       the demo's packages (no PyTorch)
├── server.py              FastAPI server: WebSocket protocol, sessions, per-step trace, heat maps, attention, word attribution, --check
├── relay.py               two-person lab: sign-in, presence, chat and email delivery (/ws/net)
├── models/                base, desktop and shipped models (ONNX + metadata), attention read-outs (*.attn.onnx),
│                          PyTorch checkpoints (optional, for Grad-CAM) and their evaluation
├── static/
│   ├── index.html
│   ├── js/os.js           window manager, dock, menu bar
│   ├── js/apps/*.js       the nine apps (Orbit, Streamly, Chatter, Mailbox, Writer, CodeForge, Terminal, Circle, Downloads)
│   ├── js/content.js      hand-written scenarios (the held-out test set)
│   ├── js/guard.js        ScreenGuard panel, WebSocket client, alerts, NSFW shield
│   ├── js/pipeline.js     "How it works" strip and the "Inside the AI" view
│   ├── js/net.js          lab client: sign-in, people online, live messages
│   ├── css/how.css        styles of the strip and the Inside the AI view
│   ├── js/capture.js      tab capture (Element/Region Capture) and DOM-snapshot fallback
│   ├── js/tour.js         guided tour
│   ├── js/scene.js        programmatic scenes for rendering training data
│   └── vendor/            Lucide icons (ISC), Inter and JetBrains Mono (OFL), modern-screenshot (MIT)
└── tools/
    ├── scenes.py          random scene and two-person lab scene generator
    ├── render_dataset.py  Playwright renderer + Tesseract OCR → manifest.jsonl
    ├── evaluate_demo.py   single-frame evaluation through the deployed pipeline
    ├── heldout_messages.json  typed test messages (sets A and B), frozen before the training text was written
    └── lab_replay.py      live end-to-end check: two browsers send each test message through the relay

screenguard/data/message_corpus.py   generator of person-to-person messages for training (all five threat labels)
screenguard/explain/occlusion.py     "What the network read": occlusion attribution over the OCR text
screenguard/explain/attention.py     "Inside the AI": fusion attention of each task's query token
```
