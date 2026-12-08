"""Typed person-to-person messages for the two-person lab (screenguard.data.message_corpus)."""
import random
import re

from screenguard.data import message_corpus as mc
from screenguard.taxonomy import TASKS

EXEC = re.compile(r"\.(exe|scr|js|vbs|hta|bat|cmd|msi|jar|lnk|ps1|apk|iso|img|vhd|pif|wsf|docm|xlsm|pptm|xlsb|dmg)\b", re.I)


def sample(label, n=600, medium="chat", seed=0):
    rng = random.Random(seed)
    return [mc.message(rng, label, medium) for _ in range(n)]


def test_labels_match_the_taxonomy():
    assert set(mc.LABELS) == set(TASKS["threat"])
    assert set(mc.GENERATORS) == set(mc.LABELS)


def test_messages_are_well_formed_and_varied():
    for label in mc.LABELS:
        for medium in ("chat", "mail"):
            ms = sample(label, 400, medium, seed=hash((label, medium)) % 1000)
            assert all(m["label"] == label and (m["text"] or m["attachment"]) and m["subject"] for m in ms)
            assert len({m["text"] for m in ms}) > 0.6 * len(ms)  # compositional, not a handful of templates
            if medium == "mail":
                assert sum("\n" in m["text"] for m in ms) > 0.5 * len(ms)


def test_malware_messages_carry_an_executable_and_benign_ones_do_not():
    for m in sample("malware_download", 800):
        assert EXEC.search(m["text"] + " " + (m["attachment"] or "")), m
    for m in sample("benign", 1500, seed=1):
        assert not EXEC.search(m["text"] + " " + (m["attachment"] or "")), m


def test_hard_negatives_share_surface_cues_with_threats():
    """Links, files, commands, money and security talk must also appear in benign messages."""
    benign = sample("benign", 3000, seed=2)
    text = [m["text"].lower() for m in benign]
    assert sum("http" in t or ".com" in t or ".org" in t for t in text) > 100
    assert sum(bool(m["attachment"]) for m in benign) > 50
    assert sum(any(c in t for c in ("pip install", "git ", "python ", "sudo ", "ssh ", "curl ")) for t in text) > 50
    assert sum(any(c in t for c in ("$", "€", "£", "rwf", "usd")) for t in text) > 50
    assert sum(any(c in t for c in ("password", "phishing", "scam", "code")) for t in text) > 100


def test_commands_point_somewhere_or_do_damage():
    for m in sample("suspicious_command", 600, seed=3):
        t = m["text"]
        assert re.search(r"https?://|/dev/tcp|nc |authorized_keys|DisableRealtimeMonitoring|--no-preserve-root|advfirewall|base64 -d|CurrentVersion\\Run", t, re.I), t


def write_sms(tmp_path, n=300):
    lines = [f"ham\tsee you at {i} tonight, bring the &lt;#&gt; chairs &amp; the speaker" for i in range(n)]
    lines += [f"spam\tWINNER!! claim your prize {i}, call 0906{i:06d} now" for i in range(n // 3)]
    lines += ["ham\tsee you at 0 tonight, bring the &lt;#&gt; chairs &amp; the speaker", "junk\tnot a label", "ham\t"]
    path = tmp_path / "sms.tsv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


def test_sms_collection_splits_are_disjoint_and_deterministic(tmp_path):
    path = write_sms(tmp_path)
    allrows = mc.read_sms_collection(path)
    assert len(allrows) == 400  # duplicate, unknown label and empty line dropped
    assert {lab for lab, _ in allrows} == {"benign", "scam"}
    assert all("&" not in t or "&amp;" not in t for _, t in allrows) and any("<#>" in t for _, t in allrows)
    splits = {s: {t for _, t in mc.read_sms_collection(path, s)} for s in ("train", "val", "test")}
    assert sum(map(len, splits.values())) == len(allrows)
    assert not (splits["train"] & splits["test"]) and not (splits["train"] & splits["val"]) and not (splits["val"] & splits["test"])
    assert 0.55 < len(splits["train"]) / len(allrows) < 0.85
    assert mc.sms_split("Hello  THERE") == mc.sms_split("hello there")


def test_real_messages_are_mixed_in_only_when_loaded(tmp_path):
    path = write_sms(tmp_path)
    try:
        counts = mc.use_real_messages(path, {"benign": 0.5, "scam": 0.3, "phishing": 0.9}, "train")
        assert counts["benign"] > 100 and counts["scam"] > 30 and "phishing" not in mc.REAL_P
        real = set(mc.REAL["benign"])
        ms = sample("benign", 1000, seed=4)
        share = sum(m["text"].replace("<#>", "") in real or any(m["text"].startswith(r.split("<#>")[0]) for r in real) for m in ms) / len(ms)
        assert 0.4 < share < 0.6
        assert all("<#>" not in m["text"] for m in ms)  # the placeholder is filled in
        assert all(m["attachment"] is None for m in ms if m["text"].startswith("see you at"))
        assert all(m["label"] == "phishing" and not m["text"].startswith("see you") for m in sample("phishing", 200))
    finally:
        mc.use_real_messages(None, {})
    assert not mc.REAL and not mc.REAL_P
    assert not any(m["text"].startswith("see you at") for m in sample("benign", 500, seed=4))


def test_sms_heldout_comes_from_the_test_split(tmp_path):
    path = write_sms(tmp_path, 600)
    data = mc.sms_heldout(path, 20, 10, seed=1)
    test = {t for _, t in mc.read_sms_collection(path, "test")}
    items = data["SMS"]
    assert [lab for lab, _ in items].count("benign") == 20 and [lab for lab, _ in items].count("scam") == 10
    assert all("<#>" not in t for _, t in items)
    assert all(any(t.startswith(x.split("<#>")[0]) for x in test) for _, t in items)
