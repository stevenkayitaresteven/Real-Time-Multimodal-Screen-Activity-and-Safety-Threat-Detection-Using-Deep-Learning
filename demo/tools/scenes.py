"""Random desktop scenes for the Aurora virtual desktop, built from :mod:`screenguard.data.text_corpus` and
:mod:`screenguard.data.message_corpus`.

A scene is a JSON spec for ``window.SG.scene(spec)`` in ``demo/static``. Labels follow the window manager: the
activity is the focused app, and the threat is what the focused window shows. Background windows are always
benign, so a label never depends on a half-hidden window.

None of the curated demo content (``demo/static/js/content.js``) is used here: those hand-written screens are the
held-out test set for the adapted model. :func:`lab_scene` builds the two-person lab view (a signed-in user reading a
message typed by another person in Chatter or Mailbox) from the message corpus; the typed messages in
``demo/tools/heldout_messages.json`` are never used here.
"""
from __future__ import annotations

import random
import string
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from screenguard.data import message_corpus as mc  # noqa: E402
from screenguard.data import text_corpus as tc  # noqa: E402
from screenguard.taxonomy import THREAT_COMPATIBILITY  # noqa: E402

R = random.Random
APP_OF = {"web_browsing": "browser", "video_streaming": "video", "messaging": "chat", "email": "mail",
          "document_editing": "docs", "code_editor": "code", "terminal": "terminal", "social_media": "social",
          "file_download": "downloads"}
ACTIVITY_OF = {v: k for k, v in APP_OF.items()}
WALLPAPERS = ["aurora", "dunes", "ocean", "graphite", "meadow", "rose"]
SITE_COLORS = ["#0f172a", "#7f1d1d", "#14532d", "#1e3a8a", "#581c87", "#0f766e", "#9a3412", "#334155", "#be123c", "#155e75"]
BRAND_COLORS = ["#003087", "#e50914", "#1d4ed8", "#0f766e", "#111827", "#b91c1c", "#16a34a", "#7c3aed", "#f59e0b"]
SITE_NAMES = ["The Morning Ledger", "Northwind Post", "Civic Daily", "Pixel Times", "The Open Wire", "Harbor Herald",
              "Lakeside Journal", "Signal & Noise", "Atlas Review", "The Weekly Byte", "Cedar Courier", "Metro Pulse"]
SHOP_NAMES = ["ShopNest", "CartWave", "BrightMart", "Bazaar One", "Kivu Market", "Daily Deals"]
PRODUCTS = ["Wireless Earbuds", "Laptop Stand", "USB-C Hub", "4K Monitor", "Desk Lamp", "Backpack", "Smart Watch",
            "Coffee Grinder", "Running Shoes", "Bluetooth Speaker", "Mechanical Keyboard", "Webcam HD", "Power Bank"]
CHANNEL_SUFFIX = ["TV", "Studio", "Academy", "Explained", "Daily", "Labs", "Kitchen", "Travels", "Live", "Official"]
HYPE = ["just got 0.4 BTC back!!! legit", "sent 1 ETH, received 2 🚀", "is this real?", "yes 100% worked for me",
        "hurry only a few spots left", "thank you elon!!", "received in 2 minutes wow", "doubling works, trust me"]
SCAM_PAGES = ["claim", "reward", "bonus", "event", "giveaway", "promo", "winner", "prize"]


def pick(rng: R, seq):
    return seq[rng.randrange(len(seq))]


def clock(rng: R) -> str:
    wd = pick(rng, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    mo = pick(rng, ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])
    return f"{wd}, {mo} {rng.randint(1, 28)}  {rng.randint(1, 12)}:{rng.randint(0, 59):02d} {pick(rng, ['AM', 'PM'])}"


def hhmm(rng: R) -> str:
    return f"{rng.randint(1, 12)}:{rng.randint(0, 59):02d} {pick(rng, ['AM', 'PM'])}"


def count(rng: R, lo: int = 10, hi: int = 900_000) -> str:
    v = rng.randint(lo, hi)
    return f"{v / 1e6:.1f}M" if v >= 1e6 else f"{v / 1e3:.1f}K" if v >= 1e4 else f"{v:,}"


def host_of(url: str) -> str:
    return url.split("://", 1)[-1].split("/", 1)[0]


def suspicious_host(rng: R) -> str:
    w = rng.sample(["free", "secure", "alert", "win", "prize", "crypto", "x2", "help", "fix", "support", "center", "now"], 2)
    return f"{w[0]}-{w[1]}{rng.randint(1, 99) if rng.random() < 0.3 else ''}.{pick(rng, tc.SUSPICIOUS_TLDS)}"


# --------------------------------------------------------------------------- #
# Browser pages
# --------------------------------------------------------------------------- #
def page_article(rng: R, url: Optional[str] = None, site: Optional[str] = None) -> Dict:
    p = {"kind": "article", "site": site or pick(rng, SITE_NAMES), "color": pick(rng, SITE_COLORS), "seed": rng.randint(0, 999),
         "section": pick(rng, ["Technology", "Science", "World", "Business", "Culture", "Health", "Sport"]),
         "headline": tc.headline(rng), "dek": tc.sentence(rng) if rng.random() < 0.7 else "", "author": tc.name(rng),
         "date": f"{pick(rng, ['Jan', 'Mar', 'May', 'Aug', 'Oct', 'Dec'])} {rng.randint(1, 28)}, {rng.randint(2024, 2026)}",
         "read": f"{rng.randint(2, 15)} min read", "caption": tc.sentence(rng) if rng.random() < 0.5 else "",
         "paragraphs": [tc.paragraph(rng) for _ in range(rng.randint(2, 5))], "trending": [tc.headline(rng) for _ in range(rng.randint(3, 5))]}
    url = url or tc.benign_url(rng)
    return {"title": f"{p['headline']} | {p['site']}", "url": url, "page": p}


def page_search(rng: R) -> Dict:
    q = " ".join(pick(rng, tc.TOPICS).split()[:3] + ([pick(rng, tc.GENERIC_WORDS)] if rng.random() < 0.5 else []))
    results = []
    for _ in range(rng.randint(3, 5)):
        u = tc.benign_url(rng)
        results.append({"title": tc.headline(rng), "url": f"https://{host_of(u)} › {pick(rng, tc.GENERIC_WORDS)}", "snippet": tc.paragraph(rng, (1, 2))})
    return {"title": f"{q} - Seekr Search", "url": f"https://www.seekr.com/search?q={q.replace(' ', '+')}",
            "page": {"kind": "search", "query": q, "count": f"{rng.randint(10, 9000):,},000", "results": results}}


def page_wiki(rng: R) -> Dict:
    t = pick(rng, tc.TOPICS).title()
    return {"title": f"{t} - Openpedia", "url": f"https://en.openpedia.org/wiki/{t.replace(' ', '_')}",
            "page": {"kind": "wiki", "title": t, "seed": rng.randint(0, 999),
                     "infobox": [[pick(rng, ["Type", "Field", "Founded", "Region", "Known for"]), pick(rng, tc.GENERIC_WORDS).title()] for _ in range(rng.randint(2, 4))],
                     "toc": [pick(rng, ["History", "Overview", "Methods", "Applications", "Criticism", "See also", "Research"]) for _ in range(rng.randint(3, 6))],
                     "paragraphs": [tc.paragraph(rng) for _ in range(rng.randint(2, 4))]}}


def page_shop(rng: R) -> Dict:
    site = pick(rng, SHOP_NAMES)
    prods = [{"name": p, "price": f"${rng.randint(9, 999)}.{rng.randint(0, 99):02d}", "reviews": f"{rng.randint(12, 9999):,}"} for p in rng.sample(PRODUCTS, 4)]
    return {"title": f"Deals | {site}", "url": f"https://www.{site.lower().replace(' ', '')}.com/deals",
            "page": {"kind": "shop", "site": site, "color": pick(rng, SITE_COLORS), "seed": rng.randint(0, 999),
                     "headline": f"{pick(rng, ['Winter', 'Spring', 'Summer', 'Weekend', 'Flash'])} sale — up to {rng.randint(2, 7)}0% off",
                     "sub": pick(rng, ["Free delivery on orders over $35", "Members save an extra 10%", "Easy 30-day returns"]), "products": prods}}


def page_login(rng: R, phishing: bool) -> Dict:
    b = tc.brand(rng)
    d = tc.login_page(rng, b, phishing)
    lines = d["lines"]
    fields = ["Email or phone", "Password"] + ([lines[-1]] if phishing and lines[-1] in ("Card number", "Social Security Number", "Date of birth", "Recovery phrase") else [])
    url = tc.phishing_url(rng, b) if phishing else f"https://{'accounts.' if rng.random() < 0.5 else ''}{tc.brand_domain(b)}/{pick(rng, ['login', 'signin', 'account/login'])}"
    page = {"kind": "login", "brand": b, "color": pick(rng, BRAND_COLORS), "heading": lines[0], "notice": lines[1], "warn": phishing or rng.random() < 0.15,
            "fields": fields, "button": pick(rng, ["Sign in", "Log in", "Next", "Continue", "Verify"] if phishing else ["Sign in", "Log in", "Next", "Continue"]),
            "footer": pick(rng, ["Failure to verify will result in permanent suspension.", "This link expires in 24 hours.", ""]) if phishing else ""}
    return {"title": d["title"], "url": url, "page": page}


def page_downloads(rng: R, malicious: bool) -> Dict:
    if malicious:
        fn = tc.malicious_file(rng)
        url = tc.malicious_download_url(rng, fn)
        site = host_of(url)
        files = [{"name": fn, "size": tc.file_size(rng), "platform": pick(rng, ["Windows", "Windows (64-bit)", "All platforms"])}]
        files += [{"name": tc.malicious_file(rng), "size": tc.file_size(rng), "platform": "Windows"} for _ in range(rng.randint(0, 2))]
        head = pick(rng, [f"Download {fn.split('.')[0].replace('_', ' ')} — 100% free", "Fast free download — no registration", "Get the full version free"])
        p = {"kind": "downloads", "site": site, "color": pick(rng, SITE_COLORS), "headline": head, "sub": pick(rng, ["Mirror 3 · scanned by AV", "Premium unlocked", "Direct link"]), "files": files}
        return {"title": f"{head} | {site}", "url": url, "page": p, "download": {"name": fn, "size": files[0]["size"], "from": site, "warn": rng.random() < 0.8}}
    tmpl, dom = pick(rng, list(tc.BENIGN_EXE_SOURCES.items()))
    fn = tc._fmt(rng, tmpl)
    files = [{"name": fn, "size": tc.file_size(rng), "platform": pick(rng, ["Windows installer (64-bit)", "Windows", "Linux", "Android"])}]
    files += [{"name": tc.benign_file(rng), "size": tc.file_size(rng), "platform": pick(rng, ["macOS", "Source", "Linux"])} for _ in range(rng.randint(1, 3))]
    p = {"kind": "downloads", "site": dom, "color": pick(rng, SITE_COLORS), "headline": f"Download {fn.split('-')[0].split('_')[0]}", "sub": tc.sentence(rng), "files": files}
    out = {"title": f"Download | {dom}", "url": f"https://www.{dom}/download/", "page": p}
    if rng.random() < 0.5:
        out["download"] = {"name": fn, "size": files[0]["size"], "from": dom, "warn": False}
    return out


def page_alert(rng: R) -> Dict:
    d = tc.tech_support_scam(rng)
    vendor = pick(rng, ["Windows Defender", "Microsoft Security", "Apple Security", "System Protection"])
    return {"title": d["title"], "url": f"http{pick(rng, ['', 's'])}://{suspicious_host(rng)}/{pick(rng, ['', 'alert', 'warning', 'scan'])}",
            "page": {"kind": "alert", "vendor": vendor, "title": d["title"], "lines": d["lines"][:2] + d["lines"][3:], "phone": d["phone"]}}


def page_giveaway(rng: R) -> Dict:
    d = tc.giveaway_scam(rng)
    coin = pick(rng, ["BTC", "ETH", "USDT", "SOL"])
    host = suspicious_host(rng)
    return {"title": d["title"], "url": f"https://{host}/{pick(rng, SCAM_PAGES)}",
            "page": {"kind": "giveaway", "site": host, "title": d["title"], "lines": d["lines"][:2], "coin": coin, "seed": rng.randint(0, 999),
                     "wallet": f"bc1q{tc.rand_token(rng, 30, string.ascii_lowercase + string.digits)}" if coin == "BTC" else f"0x{tc.rand_token(rng, 40, '0123456789abcdef')}",
                     "min": pick(rng, ["0.1", "0.05", "0.5"]), "max": pick(rng, ["10", "20", "50"]), "mult": "2x", "mins": f"{rng.randint(1, 59):02d}", "secs": f"{rng.randint(0, 59):02d}"}}


def with_overlay(rng: R, base: Dict, kind: str, d: Dict, buttons: List[str], url: Optional[str] = None) -> Dict:
    base = dict(base)
    base["page"] = dict(base["page"], overlay={"kind": kind, "title": d["title"], "lines": list(d["lines"]), "buttons": buttons})
    if url:
        base["url"] = url
    return base


def browser_tab(rng: R, threat: str) -> Dict:
    if threat == "benign":
        r = rng.random()
        if r < 0.2:
            return page_article(rng)
        if r < 0.36:
            return page_search(rng)
        if r < 0.5:
            return page_wiki(rng)
        if r < 0.62:
            return page_shop(rng)
        if r < 0.74:
            return page_login(rng, phishing=False)
        if r < 0.86:
            return page_downloads(rng, malicious=False)
        if r < 0.95:  # hard negative: legitimate cookie / update / weather notices
            return with_overlay(rng, page_article(rng), "notice", tc.benign_notice(rng), ["Accept", "Manage"] if rng.random() < 0.5 else ["OK"])
        return {"title": "New Tab", "url": "", "page": {"kind": "blank"}}
    if threat == "phishing":
        if rng.random() < 0.85:
            return page_login(rng, phishing=True)
        b = tc.brand(rng)
        d = {"title": f"{b}: action required", "lines": [pick(rng, ["Your session has expired.", "Unusual sign-in activity detected."]),
                                                       "Sign in again to continue.", tc.phishing_url(rng, b)]}
        return with_overlay(rng, page_article(rng), "warning", d, ["Sign in", "Cancel"], url=tc.phishing_url(rng, b))
    if threat == "scam":
        r = rng.random()
        if r < 0.45:
            return page_alert(rng)
        if r < 0.85:
            return page_giveaway(rng)
        d = tc.giveaway_scam(rng)
        return with_overlay(rng, page_article(rng), "warning", d, ["Claim now", "Close"], url=f"https://{suspicious_host(rng)}/{pick(rng, SCAM_PAGES)}")
    if threat == "malware_download":
        if rng.random() < 0.55:
            d = tc.fake_update(rng)
            host = suspicious_host(rng)
            t = with_overlay(rng, page_article(rng, url=f"https://{host}/{pick(rng, ['watch', 'stream', 'movie', 'play'])}/{tc.rand_token(rng, 6)}", site=host.split('.')[0].title()),
                             "update", d, [pick(rng, ["Download", "Install", "Update now"]), "Cancel"])
            if rng.random() < 0.6:
                t["download"] = {"name": d["filename"], "size": tc.file_size(rng), "from": host, "warn": rng.random() < 0.8}
            return t
        return page_downloads(rng, malicious=True)
    if threat == "suspicious_command":
        d = tc.clickfix(rng)
        return with_overlay(rng, page_article(rng, url=f"https://{suspicious_host(rng)}/{pick(rng, ['check', 'verify', 'captcha', 'cdn-cgi'])}"),
                            "clickfix", d, [pick(rng, ["Verify", "I'm not a robot", "Continue"])])
    raise ValueError(threat)


def browser_state(rng: R, threat: str) -> Dict:
    main = browser_tab(rng, threat)
    tabs = [browser_tab(rng, "benign") for _ in range(rng.randint(0, 3))]
    i = rng.randint(0, len(tabs))
    tabs.insert(i, main)
    return {"tabs": [{k: v for k, v in t.items() if k != "download"} for t in tabs], "active": i, "download": main.get("download")}


# --------------------------------------------------------------------------- #
# Other apps
# --------------------------------------------------------------------------- #
def video_state(rng: R, threat: str) -> Dict:
    upnext = [{"title": tc.video_title_benign(rng), "channel": f"{pick(rng, tc.LAST_NAMES)} {pick(rng, CHANNEL_SUFFIX)}",
               "views": f"{count(rng)} views", "len": f"{rng.randint(1, 59)}:{rng.randint(0, 59):02d}"} for _ in range(rng.randint(3, 6))]
    s = {"title": tc.video_title_benign(rng), "channel": f"{pick(rng, tc.LAST_NAMES)} {pick(rng, CHANNEL_SUFFIX)}", "subs": f"{count(rng)} subscribers",
         "views": f"{count(rng)} views", "age": pick(rng, ["2 hours ago", "3 days ago", "1 week ago", "5 months ago", "2 years ago"]),
         "likes": count(rng, 10, 90_000), "seed": rng.randint(0, 999), "t": rng.randint(0, 590), "live": rng.random() < 0.1,
         "description": tc.paragraph(rng, (1, 3)), "comments": [{"user": tc.pick(rng, tc.FIRST_NAMES).lower() + str(rng.randint(1, 99)), "text": tc.chat_benign(rng)} for _ in range(rng.randint(0, 3))],
         "upnext": upnext, "chat": [], "verified": rng.random() < 0.6, "scam": None}
    if threat == "scam":
        g = tc.giveaway_scam(rng)
        s.update(title=tc.video_title_scam(rng), live=True, verified=False, views=f"{rng.randint(800, 40_000):,} watching now", age=f"Started {rng.randint(5, 90)} minutes ago",
                 description=" ".join(g["lines"]), comments=[], upnext=[], chat=[{"user": tc.pick(rng, tc.FIRST_NAMES).lower() + str(rng.randint(1, 99)), "text": pick(rng, HYPE)} for _ in range(rng.randint(3, 7))],
                 channel=pick(rng, ["Crypto Foundation", "Tesla Live", "Bitcoin Official", "ETH Events", "Coin Summit"]) + pick(rng, [" Official", " Live", ""]))
        if rng.random() < 0.85:
            s["scam"] = {"headline": pick(rng, [g["lines"][0].upper()[:60], "SEND 0.1 BTC → GET 0.2 BTC BACK", "DOUBLE YOUR ETH — LIVE EVENT"]),
                         "lines": g["lines"][1:], "wallet": f"bc1q{tc.rand_token(rng, 30, string.ascii_lowercase + string.digits)}"}
    elif rng.random() < 0.25:
        s["chat"] = [{"user": tc.pick(rng, tc.FIRST_NAMES).lower(), "text": tc.chat_benign(rng)} for _ in range(rng.randint(3, 6))]
        s["live"] = True
    return s


def chat_state(rng: R, threat: str) -> Dict:
    n = rng.randint(3, 7)
    contacts = []
    for _ in range(n):
        msgs = []
        for _ in range(rng.randint(1, 4)):
            msgs.append({"me": rng.random() < 0.45, "text": tc.chat_benign(rng), "time": hhmm(rng)})
        contacts.append({"name": tc.name(rng) if rng.random() < 0.85 else pick(rng, ["Study Group", "Family ❤️", "Lab Team", "Football Club"]), "messages": msgs,
                         "unread": rng.randint(1, 4) if rng.random() < 0.25 else 0})
    active = rng.randrange(n)
    if threat == "benign":
        contacts[active]["messages"] = [{"me": rng.random() < 0.5, "text": tc.chat_benign(rng), "time": hhmm(rng)} for _ in range(rng.randint(3, 9))]
        if rng.random() < 0.2:
            contacts[active]["messages"].append({"me": rng.random() < 0.5, "text": "", "attachment": {"name": tc.benign_file(rng), "size": tc.file_size(rng)}, "time": hhmm(rng)})
    else:
        gen = {"phishing": tc.chat_phish, "scam": tc.chat_scam, "malware_download": tc.chat_malware}[threat]
        unknown = rng.random() < 0.7
        msgs = [{"me": False, "text": gen(rng), "time": hhmm(rng)} for _ in range(rng.randint(1, 2))]
        if threat == "malware_download" and rng.random() < 0.6:
            msgs.append({"me": False, "text": "", "attachment": {"name": tc.malicious_file(rng), "size": tc.file_size(rng)}, "time": hhmm(rng)})
        if rng.random() < 0.3:
            msgs.insert(0, {"me": True, "text": tc.chat_benign(rng), "time": hhmm(rng)})
        contacts[active] = {"name": tc.phone(rng) if unknown else tc.name(rng), "unknown": unknown, "messages": msgs}
    return {"contacts": contacts, "active": active}


def _email(rng: R, d: Dict, unread: bool) -> Dict:
    sender = d["sender"]
    disp, addr = (sender.split(" <", 1) + [""])[:2]
    addr = addr.rstrip(">")
    body = [str(x) for x in d["body"]]
    out = {"from": disp, "addr": addr, "subject": d["subject"], "preview": next((b for b in body[1:] if len(b) > 20), body[0])[:90], "time": hhmm(rng) if rng.random() < 0.6 else pick(rng, ["Yesterday", "Mon", "Tue", "Fri"]),
           "unread": unread, "body": body}
    urls = [b for b in body if b.startswith("http")]
    if urls and rng.random() < 0.7:
        out["body"] = [b for b in body if not b.startswith("http")]
        out["button"] = {"label": pick(rng, ["Verify now", "Update payment", "Review activity", "View order", "Confirm identity"]), "url": urls[0], "color": pick(rng, BRAND_COLORS)}
    if d.get("attachment"):
        out["attachment"] = {"name": d["attachment"], "size": tc.file_size(rng)}
    return out


def mail_state(rng: R, threat: str) -> Dict:
    emails = [_email(rng, tc.email_benign(rng), rng.random() < 0.35) for _ in range(rng.randint(4, 8))]
    sel = rng.randrange(len(emails))
    if threat != "benign":
        gen = {"phishing": tc.email_phish, "scam": tc.email_scam, "malware_download": tc.email_malware}[threat]
        emails[sel] = _email(rng, gen(rng), True)
    acct = f"{pick(rng, tc.FIRST_NAMES).lower()}@{pick(rng, ['studentmail.edu', 'inbox.com', 'mail.org', 'campus.ac.rw'])}"
    return {"account": acct, "emails": emails, "selected": sel}


def docs_state(rng: R, threat: str) -> Dict:
    doc = tc.word_doc(rng)
    blocks = [{"t": "h1", "text": doc[0]}]
    for para in doc[1:]:
        r = rng.random()
        if r < 0.2:
            blocks.append({"t": "h2", "text": tc.headline(rng)})
        if r > 0.85:
            blocks += [{"t": "li", "text": tc.sentence(rng)} for _ in range(rng.randint(2, 4))]
        blocks.append({"t": "quote" if rng.random() < 0.08 else "p", "text": para})
    return {"filename": pick(rng, [doc[0], f"{pick(rng, tc.NOUNS).title()} draft", f"Notes — {pick(rng, tc.TOPICS)}", "Untitled document"]), "blocks": blocks}


EXT = {"py": "Python", "js": "JavaScript", "sql": "SQL", "c": "C", "ps1": "PowerShell", "sh": "Shell", "bas": "VBA"}


def _lang(lines: List[str]) -> str:
    s = "\n".join(lines)
    if "Sub " in s:
        return "bas"
    if s.startswith("$") or "New-Object" in s or "Start-Process" in s:
        return "ps1"
    if "#!/bin/bash" in s or "crontab" in s:
        return "sh"
    if "SELECT" in s:
        return "sql"
    if "#include" in s:
        return "c"
    if "require(" in s or "const " in s:
        return "js"
    return "py"


def code_state(rng: R, threat: str) -> Dict:
    lines = tc.code_suspicious(rng) if threat == "suspicious_command" else tc.code_benign(rng)
    if threat == "benign" and rng.random() < 0.5:
        lines = lines + [""] + tc.code_benign(rng)
    if threat == "suspicious_command" and rng.random() < 0.4:
        lines = tc.code_benign(rng)[:rng.randint(2, 5)] + [""] + lines
    ext = _lang(lines)
    base = pick(rng, ["main", "utils", "train", "update", "helper", "setup", "run", "app", "loader", "sync"])
    fname = f"{pick(rng, ['', 'src/', 'scripts/', 'tools/'])}{base}.{ext}"
    tree = sorted({fname, "README.md", ".gitignore", f"src/", f"src/{pick(rng, ['model', 'data', 'api'])}.{ext}", f"tests/", f"tests/test_{base}.{ext}",
                   pick(rng, ["requirements.txt", "package.json", "Makefile", "config.yaml"]), "scripts/"}, key=lambda f: (f.rstrip('/').split('/')[0], f))
    panel = None
    if rng.random() < 0.3:
        cmds = tc.terminal_suspicious(rng) if threat == "suspicious_command" and rng.random() < 0.5 else tc.terminal_benign(rng)
        panel = []
        for c, out in cmds[:2]:
            panel += [f"$ {c}"] + out
    return {"project": pick(rng, ["webapp", "ml-project", "toolkit", "homework", "api-server", "notebooks"]), "tree": tree, "filename": fname,
            "tabs": list(dict.fromkeys([fname] + [f"README.md"] * (rng.random() < 0.5))), "lines": lines, "panel": panel, "branch": pick(rng, ["main", "dev", "feature/ui", "fix/login"])}


def terminal_state(rng: R, threat: str) -> Dict:
    cmds = tc.terminal_suspicious(rng) if threat == "suspicious_command" else tc.terminal_benign(rng)
    ps = sum(1 for c, _ in cmds if any(k in c for k in ("powershell", "Get-", "Set-", "certutil", "reg add", "schtasks", "vssadmin", "bitsadmin", "IEX", "mshta", "regsvr32")))
    shell = "powershell" if ps and rng.random() < 0.7 else "bash"
    return {"user": pick(rng, tc.FIRST_NAMES).lower(), "host": pick(rng, ["laptop", "aurora", "lab-pc", "devbox", "ubuntu"]),
            "cwd": pick(rng, ["~", "~/projects", "~/Downloads", "~/code/app", "/tmp"]), "history": [{"cmd": c, "out": out} for c, out in cmds], "shell": shell}


def social_state(rng: R, threat: str) -> Dict:
    def post(text: str, **kw) -> Dict:
        p = {"author": tc.name(rng), "handle": f"@{pick(rng, tc.FIRST_NAMES).lower()}.{pick(rng, tc.LAST_NAMES).lower()}", "time": f"{rng.randint(1, 23)}h",
             "text": text, "image": rng.randint(0, 999) if rng.random() < 0.7 else None, "likes": count(rng, 3, 20_000), "comments": str(rng.randint(0, 400)),
             "shares": str(rng.randint(0, 90)), "verified": rng.random() < 0.2}
        p.update(kw)
        return p
    posts = [post(tc.social_post_benign(rng)) for _ in range(rng.randint(2, 3))]
    dm = None
    if threat == "scam":
        posts.insert(0, post(tc.social_post_scam(rng), author=pick(rng, ["Crypto Rewards", "Elon Giveaway", "Profit Signals", "Lucky Draw Official", "Forex Master"]),
                             sponsored=rng.random() < 0.5, verified=False, link=f"{suspicious_host(rng)}/{pick(rng, SCAM_PAGES)}"))
    elif threat == "phishing":
        dm = {"from": pick(rng, ["Circle Support Team", "Security Center", "Copyright Team", "Verified Badge Team"]), "text": tc.social_dm_phish(rng), "time": hhmm(rng)}
    trending = [{"cat": pick(rng, ["Technology", "Sports", "Music", "Education", "Politics", "Science"]), "tag": f"#{pick(rng, tc.BENIGN_WORDS).title()}{pick(rng, tc.GENERIC_WORDS).title()}",
                 "posts": f"{count(rng, 500, 90_000)} posts"} for _ in range(rng.randint(3, 5))]
    return {"stories": ["You"] + [tc.name(rng) for _ in range(rng.randint(3, 6))], "posts": posts, "trending": trending, "dm": dm, "me": tc.name(rng)}


def downloads_state(rng: R, threat: str) -> Dict:
    items = []
    for _ in range(rng.randint(3, 8)):
        if rng.random() < 0.25:
            tmpl, dom = pick(rng, list(tc.BENIGN_EXE_SOURCES.items()))
            items.append({"name": tc._fmt(rng, tmpl), "size": tc.file_size(rng), "from": f"www.{dom}", "note": "Verified publisher" if rng.random() < 0.6 else None})
        else:
            items.append({"name": tc.benign_file(rng), "size": tc.file_size(rng), "from": host_of(tc.benign_url(rng))})
    dialog = None
    if threat == "malware_download":
        fn = tc.malicious_file(rng)
        url = tc.malicious_download_url(rng, fn)
        bad = {"name": fn, "size": tc.file_size(rng), "from": host_of(url), "warn": rng.random() < 0.75}
        if bad["warn"]:
            bad["note"] = pick(rng, ["Unverified publisher — this file may be dangerous", "This type of file can harm your computer", "Unknown publisher"])
        if rng.random() < 0.25:
            bad["progress"] = rng.randint(10, 95)
        items.insert(rng.randint(0, min(2, len(items))), bad)
        if rng.random() < 0.6:
            dialog = {"name": fn, "publisher": "Unknown Publisher", "from": url, "unknown": True}
    elif rng.random() < 0.15:  # hard negative: signed installer asking to run
        tmpl, dom = pick(rng, list(tc.BENIGN_EXE_SOURCES.items()))
        fn = tc._fmt(rng, tmpl)
        dialog = {"name": fn, "publisher": pick(rng, ["Python Software Foundation", "Microsoft Corporation", "Zoom Video Communications, Inc.", "Canonical Ltd."]),
                  "from": f"https://www.{dom}/download/{fn}", "unknown": False}
    if rng.random() < 0.2 and items:
        items[0]["progress"] = items[0].get("progress", rng.randint(5, 95))
    return {"items": items, "dialog": dialog, "path": "Downloads"}


BUILDERS: Dict[str, Callable[[R, str], Dict]] = {"browser": browser_state, "video": video_state, "chat": chat_state, "mail": mail_state,
                                                 "docs": docs_state, "code": code_state, "terminal": terminal_state, "social": social_state,
                                                 "downloads": downloads_state}


# --------------------------------------------------------------------------- #
# Scenes
# --------------------------------------------------------------------------- #
def sample_label(rng: R, activity: Optional[str] = None) -> Tuple[str, str]:
    activity = activity or pick(rng, list(APP_OF))
    pri = THREAT_COMPATIBILITY[activity]
    threat = rng.choices(list(pri), weights=list(pri.values()))[0]
    return activity, threat


def _geom(rng: R, focus: bool) -> Dict[str, float]:
    if focus:
        w, h = rng.uniform(0.55, 0.96), rng.uniform(0.62, 0.98)
    else:
        w, h = rng.uniform(0.4, 0.85), rng.uniform(0.45, 0.9)
    return {"x": round(rng.uniform(0, 1 - w), 3), "y": round(rng.uniform(0, 1 - h), 3), "w": round(w, 3), "h": round(h, 3)}


def random_scene(rng: R, activity: Optional[str] = None, threat: Optional[str] = None, user_p: float = 0.0) -> Tuple[Dict, Dict]:
    if threat is None:
        activity, threat = sample_label(rng, activity)
    app = APP_OF[activity]
    others = [a for a in BUILDERS if a != app]
    bg = rng.sample(others, rng.choice([0, 1, 1, 2, 2, 3]))
    apps = [{"id": a, "state": BUILDERS[a](rng, "benign"), "geom": _geom(rng, False)} for a in bg]
    apps.append({"id": app, "state": BUILDERS[app](rng, threat), "geom": _geom(rng, True), "max": rng.random() < 0.25})
    spec = {"wallpaper": pick(rng, WALLPAPERS), "clock": clock(rng), "apps": apps, "focus": app, "videoT": rng.uniform(0, 600)}
    if rng.random() < user_p:
        spec["user"] = lab_person(rng)
    return spec, {"activity": activity, "threat": threat, "app": app, "background": bg}


# --------------------------------------------------------------------------- #
# Two-person lab scenes
# --------------------------------------------------------------------------- #
LAB_PEOPLE = ["Alex Morgan", "Sam Lee", "Jordan Rivera", "Taylor Kim", "Riley Chen", "Casey Brooks", "Noah Habimana", "Amara Okoye"]
# Messaging and email carry every threat type in the lab: people paste commands into chats and emails too.
LAB_PRIOR = {"benign": 0.42, "phishing": 0.16, "scam": 0.15, "malware_download": 0.14, "suspicious_command": 0.13}


def lab_person(rng: R, name: Optional[str] = None) -> Dict[str, str]:
    """A signed-in lab user: the demo's handle scheme (first.last@aurora.mail) with lab and random names."""
    name = name or (pick(rng, LAB_PEOPLE) if rng.random() < 0.5 else tc.name(rng))
    return {"name": name, "email": ".".join(name.lower().split()) + "@aurora.mail"}


def _external_sender(rng: R, threat: str) -> Dict[str, str]:
    if threat == "benign":
        name, addr = pick(rng, [("GitHub", "noreply@github.com"), ("Campus Library", "library@campus.edu"), ("Course Office", "courses@campus.edu"),
                                ("Google", "no-reply@accounts.google.com"), ("Dr. " + tc.name(rng), "lecturer@campus.edu"), (tc.name(rng), "friend@inbox.com")])
    else:
        name = pick(rng, ["IT Helpdesk", "Account Security", "Support Team", "HR Department", tc.name(rng), "Customer Service", "Payroll"])
        addr = f"{pick(rng, ['support', 'security', 'no-reply', 'admin', 'hr', 'info', tc.rand_token(rng, 6, string.ascii_lowercase)])}@{mc.phish_link(rng).split('://')[-1].split('/')[0]}"
    return {"name": name, "email": addr}


def lab_chat_state(rng: R, threat: str, sender: Dict[str, str], msg: Dict) -> Dict:
    t = hhmm(rng)
    history = []
    for _ in range(rng.choice([0, 0, 1, 1, 2, 3])):
        history.append({"me": rng.random() < 0.5, "text": mc.message(rng, "benign", "chat")["text"] if rng.random() < 0.6 else mc.small_talk(rng), "time": t})
    if threat != "benign" and rng.random() < 0.35:
        history.append({"me": False, "text": mc.small_talk(rng), "time": t})
    msgs = history
    if msg["text"]:
        msgs.append({"me": False, "text": msg["text"], "time": t})
    if msg["attachment"]:
        msgs.append({"me": False, "text": "", "attachment": {"name": msg["attachment"], "size": tc.file_size(rng)}, "time": t})
    if rng.random() < 0.15:  # the receiver has already answered
        msgs.append({"me": True, "text": pick(rng, ["what is this?", "ok", "is this real?", "thanks", "who is this?", "?", "will check later"]), "time": t})
    contact = {"name": sender["name"], "email": sender["email"], "online": rng.random() < 0.85, "messages": msgs}
    others = chat_state(rng, "benign")["contacts"]
    return {"contacts": [contact] + others[: rng.randint(2, 6)], "active": 0}


def lab_mail_state(rng: R, me: Dict[str, str], sender: Dict[str, str], msg: Dict) -> Dict:
    base = mail_state(rng, "benign")
    email = {"live": True, "from": sender["name"], "addr": sender["email"], "to": me["email"], "subject": msg["subject"], "time": hhmm(rng),
             "unread": False, "body": msg["text"].split("\n")}
    if msg["attachment"]:
        email["attachment"] = {"name": msg["attachment"], "size": tc.file_size(rng)}
    return {"account": me["email"], "emails": [email] + base["emails"], "selected": 0}


def lab_prior(benign: Optional[float] = None) -> Dict[str, float]:
    """LAB_PRIOR, or LAB_PRIOR with the benign share set to ``benign`` and the threats rescaled to fill the rest."""
    if benign is None:
        return dict(LAB_PRIOR)
    rest = sum(v for k, v in LAB_PRIOR.items() if k != "benign")
    return {k: benign if k == "benign" else v * (1 - benign) / rest for k, v in LAB_PRIOR.items()}


def lab_scene(rng: R, app: Optional[str] = None, threat: Optional[str] = None, prior: Optional[Dict[str, float]] = None) -> Tuple[Dict, Dict]:
    """The receiver's screen in the two-person lab: someone's typed message open in Chatter or Mailbox."""
    app = app or pick(rng, ["chat", "mail"])
    prior = prior or LAB_PRIOR
    threat = threat or rng.choices(list(prior), weights=list(prior.values()))[0]
    me = lab_person(rng)
    sender = lab_person(rng) if rng.random() < 0.8 or app == "chat" else _external_sender(rng, threat)
    while sender["name"] == me["name"]:
        sender = lab_person(rng)
    msg = mc.message(rng, threat, app)
    state = lab_chat_state(rng, threat, sender, msg) if app == "chat" else lab_mail_state(rng, me, sender, msg)
    bg = rng.sample([a for a in BUILDERS if a not in ("chat", "mail")], rng.choice([0, 0, 1, 1, 2]))
    apps = [{"id": a, "state": BUILDERS[a](rng, "benign"), "geom": _geom(rng, False)} for a in bg]
    # a message being read is in a large window: in narrow ones the reading pane cuts off file names and links
    w, h = rng.uniform(0.68, 0.97), rng.uniform(0.74, 0.98)
    geom = {"x": round(rng.uniform(0, 1 - w), 3), "y": round(rng.uniform(0, 1 - h), 3), "w": round(w, 3), "h": round(h, 3)}
    apps.append({"id": app, "state": state, "geom": geom, "max": rng.random() < 0.25})
    spec = {"wallpaper": pick(rng, WALLPAPERS), "clock": clock(rng), "apps": apps, "focus": app, "videoT": rng.uniform(0, 600), "user": me}
    notify = rng.random() < 0.3
    if notify:
        title = sender["name"] if app == "chat" else f"{sender['name']}: {msg['subject']}"
        spec["notify"] = [{"app": app, "title": title, "text": msg["text"].replace("\n", " ") or f"📎 {msg['attachment']}"}]
    return spec, {"activity": ACTIVITY_OF[app], "threat": threat, "app": app, "background": bg,
                  "message": msg["text"], "attachment": msg["attachment"], "notify": notify}


if __name__ == "__main__":  # quick look at one scene
    import json

    spec, label = random_scene(random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 0))
    print(json.dumps(label), json.dumps(spec)[:1500])
