"""Independent evidence validation.

A task is kept only if every evidence element it depends on is
  1. inside the final (degraded) image and large enough to read,
  2. not covered by the stamp overlay (DOM hit-testing at render time), and
  3. legible: an independent OCR engine (RapidOCR, not one of the evaluated models) reads
     text inside the element's box that matches what the DOM says is printed there.
Elements without text (chart bars) are checked for 1 only.
"""
from __future__ import annotations

import difflib
import re

import cv2
import numpy as np

MIN_TEXT_H = 8.0      # px; below this a glyph is not reliably readable
MAX_OCCLUDED = 0.0    # any stamp overlap on an evidence element rejects the task
MIN_SIM = 0.8         # OCR vs DOM text similarity

_ocr = None


def _engine():
    global _ocr
    if _ocr is None:
        import os
        from rapidocr_onnxruntime import RapidOCR
        n = int(os.environ.get("PNL_OCR_THREADS", "0"))  # build workers set this to avoid oversubscription
        _ocr = RapidOCR(intra_op_num_threads=n, inter_op_num_threads=1) if n > 0 else RapidOCR()
    return _ocr


def decode(img_bytes: bytes):
    return cv2.imdecode(np.frombuffer(img_bytes, np.uint8), cv2.IMREAD_COLOR)


def ocr_tokens(img) -> list[tuple[float, float, float, float, str]]:
    """Run OCR once on the whole image. Returns (x0, y0, x1, y1, text) per detected line."""
    res, _ = _engine()(img)
    out = []
    for quad, text, _conf in res or []:
        q = np.array(quad, dtype=float)
        out.append((q[:, 0].min(), q[:, 1].min(), q[:, 0].max(), q[:, 1].max(), text))
    return out


def _norm(s: str) -> str:
    return re.sub(r"[^0-9a-z]", "", s.lower())


def _ocr_in_box(tokens, b, pad=4.0) -> str:
    x0, y0, x1, y1 = b["x"] - pad, b["y"] - pad, b["x"] + b["w"] + pad, b["y"] + b["h"] + pad
    hits = []
    for tx0, ty0, tx1, ty1, text in tokens:
        cx, cy = (tx0 + tx1) / 2, (ty0 + ty1) / 2
        overlap = max(0.0, min(x1, tx1) - max(x0, tx0)) / max(tx1 - tx0, 1)
        if y0 <= cy <= y1 and (x0 <= cx <= x1 or overlap > 0.3):
            hits.append((ty0, tx0, text))
    return " ".join(t for _, _, t in sorted(hits))


def _tokens(s: str) -> list[str]:
    s = s.encode("ascii", "ignore").decode()  # the OCR model is Latin-only; Devanagari is decoration here
    return [t for t in (_norm(x) for x in re.split(r"[\s/|:]+", s)) if t]


_FOLD = str.maketrans("oilszb", "011528")  # characters OCR engines routinely swap


def legible(expected: str, got: str) -> bool:
    return _legible(expected, got) or _legible(expected, got, fold=True)


def _legible(expected: str, got: str, fold: bool = False) -> bool:
    """Order-free match: OCR reads table cells in its own order, so compare token bags."""
    exp, g = _tokens(expected), _norm(got)
    if fold:
        exp, g = [t.translate(_FOLD) for t in exp], g.translate(_FOLD)
    if not exp:
        return True
    if "".join(exp) in g:
        return True
    hit = 0
    for t in exp:
        if t in g:
            hit += 1
        elif len(t) > 4:
            m = difflib.SequenceMatcher(None, t, g).find_longest_match(0, len(t), 0, len(g)).size
            hit += m / len(t) >= MIN_SIM
    return hit / len(exp) >= MIN_SIM


def ocr_crop(img, b, pad=6) -> str:
    """Fallback: OCR just the evidence region, upscaled. Still the same independent engine."""
    H, W = img.shape[:2]
    x0, y0 = max(int(b["x"] - pad), 0), max(int(b["y"] - pad), 0)
    x1, y1 = min(int(b["x"] + b["w"] + pad), W), min(int(b["y"] + b["h"] + pad), H)
    crop = img[y0:y1, x0:x1]
    if crop.size == 0:
        return ""
    f = max(1.0, 48 / max(crop.shape[0], 1))
    crop = cv2.resize(crop, None, fx=min(f, 4), fy=min(f, 4), interpolation=cv2.INTER_CUBIC)
    crop = cv2.copyMakeBorder(crop, 20, 20, 20, 20, cv2.BORDER_REPLICATE)
    res, _ = _engine()(crop)
    return " ".join(r[1] for r in res or [])


def check_evidence(task: dict, boxes: dict, img, tokens) -> tuple[bool, str]:
    H, W = img.shape[:2]
    for key in task["evidence"]:
        b = boxes.get(key)
        if b is None:
            return False, f"missing:{key}"
        if b["x"] < 0 or b["y"] < 0 or b["x"] + b["w"] > W or b["y"] + b["h"] > H:
            return False, f"out_of_frame:{key}"
        if b["occluded"] > MAX_OCCLUDED:
            return False, f"occluded:{key}"
        text = b.get("text", "")
        if text:
            if b["h"] < MIN_TEXT_H:
                return False, f"too_small:{key}"
            if tokens is not None and not legible(text, _ocr_in_box(tokens, b)) \
                    and not legible(text, ocr_crop(img, b)):
                return False, f"illegible:{key}"
    return True, "ok"
