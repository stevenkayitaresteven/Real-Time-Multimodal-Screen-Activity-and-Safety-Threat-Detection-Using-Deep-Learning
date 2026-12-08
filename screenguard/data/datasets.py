"""PyTorch datasets.

* :class:`ManifestDataset`      – any JSONL manifest of screenshots + text + (partial) labels.
* :class:`SyntheticDataset`     – renders synthetic screens on the fly (no disk needed).
* :class:`ImageFolderComposite` – an image-classification dataset (e.g. NSFW) in
  ImageFolder layout, optionally composited into synthetic screen context.

Manifest record format (one JSON object per line)::

    {"image": "images/000001.jpg",      # relative to the manifest's folder (or absolute)
     "text": "visible screen text",     # ground-truth or OCR text ("ocr_text" also supported)
     "activity": "email",               # any label may be null / missing
     "threat": "phishing",
     "nsfw": null}
"""
from __future__ import annotations

import json
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import torch
from PIL import Image
from torch.utils.data import Dataset

from ..taxonomy import IGNORE_INDEX, NSFW_CLASSES, TASKS, label_to_index
from ..text.tokenizer import ByteTokenizer
from .ocr_noise import corrupt
from .preprocess import IMAGENET_MEAN, IMAGENET_STD, to_uint8_chw
from .synthetic import ScreenGenerator

_MEAN = torch.tensor(IMAGENET_MEAN).view(3, 1, 1)
_STD = torch.tensor(IMAGENET_STD).view(3, 1, 1)


def read_manifest(path: str) -> List[Dict]:
    """Read a JSONL manifest; image paths are returned as absolute paths."""
    root = Path(path).resolve().parent
    out = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            img = Path(rec["image"])
            rec["image"] = str(img if img.is_absolute() else root / img)
            out.append(rec)
    return out


def augment_uint8(x: torch.Tensor) -> torch.Tensor:
    """Light photometric + geometric augmentation that preserves UI semantics.

    No horizontal flips (they invert layout conventions such as chat bubble
    sides and left-hand sidebars) and only mild translation/scale.
    """
    x = x.float() / 255.0
    if torch.rand(()) < 0.8:  # brightness / contrast
        b = 1.0 + (torch.rand(()) - 0.5) * 0.4
        c = 1.0 + (torch.rand(()) - 0.5) * 0.4
        m = x.mean()
        x = ((x - m) * c + m) * b
    if torch.rand(()) < 0.05:
        x = x.mean(0, keepdim=True).expand(3, -1, -1)
    if torch.rand(()) < 0.3:  # small translation with edge padding
        _, h, w = x.shape
        dy, dx = int((torch.rand(()) - 0.5) * 0.08 * h), int((torch.rand(()) - 0.5) * 0.08 * w)
        x = torch.roll(x, shifts=(dy, dx), dims=(1, 2))
    if torch.rand(()) < 0.1:  # simulate low-quality capture / video compression blur
        x = torch.nn.functional.avg_pool2d(x.unsqueeze(0), 3, 1, 1).squeeze(0)
    return x.clamp(0, 1)


def normalize(x: torch.Tensor) -> torch.Tensor:
    """float [0,1] or uint8 CHW -> ImageNet-normalised float."""
    if x.dtype == torch.uint8:
        x = x.float() / 255.0
    return (x - _MEAN) / _STD


def _labels(rec: Dict) -> Dict[str, torch.Tensor]:
    return {t: torch.tensor(label_to_index(t, rec.get(t)), dtype=torch.long) for t in TASKS}


class ManifestDataset(Dataset):
    def __init__(self, manifests: Sequence[str], img_size: Tuple[int, int], tokenizer: ByteTokenizer,
                 text_field: str = "text", ocr_noise_p: float = 0.0, augment: bool = False, preload: bool = True,
                 return_text: bool = False, drop_text: bool = False, preload_workers: int = 8):
        self.records: List[Dict] = []
        for m in manifests:
            self.records.extend(read_manifest(m))
        if not self.records:
            raise ValueError(f"No records found in {list(manifests)}")
        self.img_size = tuple(img_size)
        self.tok = tokenizer
        self.text_field = text_field
        self.ocr_noise_p = ocr_noise_p
        self.augment = augment
        self.return_text = return_text
        self.drop_text = drop_text
        self.cache: Optional[np.ndarray] = None
        if preload:
            self.cache = np.zeros((len(self.records), 3, *self.img_size), dtype=np.uint8)

            def load(i):
                with Image.open(self.records[i]["image"]) as im:
                    self.cache[i] = to_uint8_chw(im, self.img_size)

            with ThreadPoolExecutor(preload_workers) as ex:
                list(ex.map(load, range(len(self.records))))

    def __len__(self) -> int:
        return len(self.records)

    def _image(self, i: int) -> torch.Tensor:
        if self.cache is not None:
            return torch.from_numpy(self.cache[i])
        with Image.open(self.records[i]["image"]) as im:
            return torch.from_numpy(to_uint8_chw(im, self.img_size))

    def get_text(self, i: int) -> str:
        rec = self.records[i]
        return rec.get(self.text_field) or rec.get("text") or ""

    def __getitem__(self, i: int) -> Dict:
        rec = self.records[i]
        img = self._image(i)
        img = normalize(augment_uint8(img) if self.augment else img)
        text = "" if self.drop_text else self.get_text(i)
        if self.ocr_noise_p > 0:
            text = corrupt(text, self.ocr_noise_p, random.Random(int(torch.randint(0, 2**31 - 1, ()).item())))
        out = {"image": img, "text_ids": torch.from_numpy(self.tok.encode(text)), **_labels(rec)}
        if self.return_text:
            out["text"] = text
        return out

    def label_counts(self) -> Dict[str, Dict[str, int]]:
        counts: Dict[str, Dict[str, int]] = {t: {} for t in TASKS}
        for r in self.records:
            for t in TASKS:
                lab = r.get(t)
                if lab:
                    counts[t][lab] = counts[t].get(lab, 0) + 1
        return counts


class SyntheticDataset(Dataset):
    """On-the-fly synthetic screens; sample ``i`` is deterministic given ``seed``."""

    def __init__(self, n: int, img_size: Tuple[int, int], tokenizer: ByteTokenizer, seed: int = 0,
                 width: int = 640, height: int = 360, mobile_p: float = 0.2, ocr_noise_p: float = 0.0,
                 augment: bool = False, return_text: bool = False):
        self.n = n
        self.gen = ScreenGenerator(width, height, mobile_p, seed)
        self.img_size = tuple(img_size)
        self.tok = tokenizer
        self.ocr_noise_p = ocr_noise_p
        self.augment = augment
        self.return_text = return_text

    def __len__(self) -> int:
        return self.n

    def __getitem__(self, i: int) -> Dict:
        s = self.gen.generate(i)
        img = torch.from_numpy(to_uint8_chw(s.image, self.img_size))
        img = normalize(augment_uint8(img) if self.augment else img)
        text = corrupt(s.text, self.ocr_noise_p, random.Random(i)) if self.ocr_noise_p > 0 else s.text
        out = {"image": img, "text_ids": torch.from_numpy(self.tok.encode(text)),
               **_labels({"activity": s.activity, "threat": s.threat})}
        if self.return_text:
            out["text"] = text
        return out


class ImageFolderComposite(Dataset):
    """Image-classification data (default: NSFW classes) with screen-context compositing.

    With probability ``composite_p`` the image is pasted into the media slot of
    a synthetic screen (browser article, video player, social feed or chat),
    which closes the domain gap between curated photos and how such content
    actually appears on a screen.  Composited samples carry all three labels;
    raw samples carry only the image label and empty text.
    """

    EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}

    def __init__(self, root: str, img_size: Tuple[int, int], tokenizer: ByteTokenizer, task: str = "nsfw",
                 classes: Sequence[str] = tuple(NSFW_CLASSES), composite_p: float = 0.7, seed: int = 0,
                 augment: bool = False, return_text: bool = False):
        self.items: List[Tuple[str, str]] = []
        for c in classes:
            d = Path(root) / c
            if d.is_dir():
                self.items += [(str(p), c) for p in sorted(d.rglob("*")) if p.suffix.lower() in self.EXTS]
        if not self.items:
            raise ValueError(f"No images found under {root}/<class>/ for classes {list(classes)}")
        self.task = task
        self.img_size = tuple(img_size)
        self.tok = tokenizer
        self.composite_p = composite_p
        self.gen = ScreenGenerator(seed=seed)
        self.seed = seed
        self.augment = augment
        self.return_text = return_text
        self.epoch = 0

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, i: int) -> Dict:
        path, label = self.items[i]
        rng = random.Random(hash((self.seed, self.epoch, i)) & 0xFFFFFFFF)
        with Image.open(path) as im:
            im = im.convert("RGB")
            rec = {self.task: label}
            text = ""
            if rng.random() < self.composite_p:
                s = self.gen.sample(rng, content_image=im)
                im = s.image
                text = s.text
                rec.update({"activity": s.activity, "threat": s.threat})
            img = torch.from_numpy(to_uint8_chw(im, self.img_size))
        img = normalize(augment_uint8(img) if self.augment else img)
        out = {"image": img, "text_ids": torch.from_numpy(self.tok.encode(text)), **_labels(rec)}
        if self.return_text:
            out["text"] = text
        return out
