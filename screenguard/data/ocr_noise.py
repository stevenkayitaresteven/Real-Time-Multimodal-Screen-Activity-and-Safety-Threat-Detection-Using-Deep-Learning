"""Simulate OCR errors on ground-truth screen text.

Models trained on perfect text over-trust it and degrade sharply on real OCR
output.  This augmentation injects the error types commonly produced by OCR
engines on screen content: visually confusable characters, dropped and
merged words, lost lines, and spurious punctuation.
"""
from __future__ import annotations

import random

CONFUSIONS = {
    "o": ["0", "O"], "0": ["o", "O"], "O": ["0"], "l": ["1", "I", "|"], "1": ["l", "I"], "I": ["l", "1"],
    "i": ["l", "!"], "e": ["c"], "c": ["e"], "S": ["5"], "5": ["S"], "B": ["8"], "8": ["B"], "g": ["q", "9"],
    "a": ["o"], "u": ["v"], "v": ["u"], "n": ["h"], "h": ["n"], "t": ["f"], "f": ["t"], ".": [",", ""],
    ",": ["."], ":": [";", "."], "/": ["l", "|"], "-": ["~", ""], "_": ["-", " "],
}
MULTI = [("m", "rn"), ("rn", "m"), ("w", "vv"), ("cl", "d"), ("d", "cl")]


def corrupt(text: str, p: float, rng: random.Random) -> str:
    """Corrupt ``text`` with per-character error rate ``p`` (0 disables)."""
    if p <= 0 or not text:
        return text
    lines = text.split("\n")
    lines = [ln for ln in lines if rng.random() > p * 2]  # dropped lines (missed text blocks)
    out_lines = []
    for line in lines:
        chars = []
        i = 0
        while i < len(line):
            ch = line[i]
            r = rng.random()
            if r < p * 0.15:
                for a, b in MULTI:
                    if line.startswith(a, i):
                        chars.append(b)
                        i += len(a)
                        break
                else:
                    chars.append(ch)
                    i += 1
                continue
            if r < p * 0.6 and ch in CONFUSIONS:
                chars.append(rng.choice(CONFUSIONS[ch]))
            elif r < p * 0.75:
                pass  # deletion
            elif r < p * 0.85 and ch == " ":
                pass  # merged words
            elif r < p * 0.9:
                chars.append(ch + rng.choice(" .,'"))  # insertion
            elif r < p:
                chars.append(ch.swapcase())
            else:
                chars.append(ch)
            i += 1
        out_lines.append("".join(chars))
    return "\n".join(out_lines)
