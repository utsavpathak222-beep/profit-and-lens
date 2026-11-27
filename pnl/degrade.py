"""Photo-like degradations at four levels, with exact box tracking.

Every geometric step is a 3x3 homography applied to the image AND to each evidence box's
four corners, so validation always knows where the evidence ended up.

Level 0: clean scan. Level 1: light phone scan. Level 2: handheld photo. Level 3: bad photo.
"""
from __future__ import annotations

import random

import cv2
import numpy as np

LEVELS = {
    0: dict(rot=0.0, persp=0.0, blur=0.0, jpeg=95, gamma=1.0, noise=0.0, shadow=0.0, scale=1.0),
    1: dict(rot=1.0, persp=0.0, blur=0.3, jpeg=75, gamma=1.0, noise=2.0, shadow=0.0, scale=1.0),
    2: dict(rot=2.0, persp=0.015, blur=0.55, jpeg=60, gamma=1.2, noise=4.0, shadow=0.2, scale=0.95),
    3: dict(rot=3.0, persp=0.03, blur=0.8, jpeg=45, gamma=1.4, noise=6.0, shadow=0.35, scale=0.9),
}


def _homography(w: int, h: int, p: dict, rng: random.Random) -> tuple[np.ndarray, int, int]:
    s = p["scale"]
    S = np.diag([s, s, 1.0])
    w2, h2 = int(w * s), int(h * s)
    ang = rng.uniform(-p["rot"], p["rot"])
    R = np.vstack([cv2.getRotationMatrix2D((w2 / 2, h2 / 2), ang, 1.0), [0, 0, 1]])
    H = R @ S
    if p["persp"]:
        d = p["persp"] * min(w2, h2)
        src = np.float32([[0, 0], [w2, 0], [w2, h2], [0, h2]])
        dst = src + np.float32([[rng.uniform(0, d), rng.uniform(0, d)], [-rng.uniform(0, d), rng.uniform(0, d)],
                                [-rng.uniform(0, d), -rng.uniform(0, d)], [rng.uniform(0, d), -rng.uniform(0, d)]])
        H = cv2.getPerspectiveTransform(src, dst) @ H
    # pad so nothing is cropped: shift the warped corners into the positive quadrant
    corners = cv2.perspectiveTransform(np.float32([[[0, 0], [w, 0], [w, h], [0, h]]]), H)[0]
    mn, mx = corners.min(0), corners.max(0)
    pad = 12
    T = np.array([[1, 0, -mn[0] + pad], [0, 1, -mn[1] + pad], [0, 0, 1]])
    return T @ H, int(mx[0] - mn[0] + 2 * pad), int(mx[1] - mn[1] + 2 * pad)


def degrade(png: bytes, boxes: dict, level: int, seed: int | str) -> tuple[bytes, dict]:
    if level == 0:
        return png, boxes
    rng = random.Random(f"degrade:{seed}:{level}")
    p = LEVELS[level]
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    H, W2, H2 = _homography(w, h, p, rng)
    bg = tuple(int(rng.uniform(90, 160)) for _ in range(3))  # desk / table colour behind the paper
    img = cv2.warpPerspective(img, H, (W2, H2), flags=cv2.INTER_AREA, borderValue=bg)

    out_boxes = {}
    for k, b in boxes.items():
        pts = np.float32([[[b["x"], b["y"]], [b["x"] + b["w"], b["y"]],
                           [b["x"] + b["w"], b["y"] + b["h"]], [b["x"], b["y"] + b["h"]]]])
        q = cv2.perspectiveTransform(pts, H)[0]
        mn, mx = q.min(0), q.max(0)
        out_boxes[k] = {**b, "x": float(mn[0]), "y": float(mn[1]), "w": float(mx[0] - mn[0]), "h": float(mx[1] - mn[1])}

    f = img.astype(np.float32)
    if p["shadow"]:  # soft directional shadow, like a hand or phone over the page
        gx = np.linspace(0, 1, W2)[None, :] if rng.random() < 0.5 else np.linspace(1, 0, W2)[None, :]
        gy = np.linspace(0, 1, H2)[:, None]
        mask = 1 - p["shadow"] * np.clip(gx * 0.7 + gy * 0.3, 0, 1)
        f *= mask[..., None]
    if p["gamma"] != 1.0:  # low light
        f = 255 * (f / 255) ** p["gamma"]
        f[..., 0] *= 0.95  # slight warm cast
    if p["noise"]:
        f += np.random.default_rng(rng.randint(0, 2**31)).normal(0, p["noise"], f.shape)
    img = np.clip(f, 0, 255).astype(np.uint8)
    if p["blur"]:
        img = cv2.GaussianBlur(img, (0, 0), p["blur"])
    ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, p["jpeg"]])
    return enc.tobytes(), out_boxes
