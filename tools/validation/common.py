"""Shared helpers for the Phase 1.5 validation harness (synthetic scenes built from assets/test_image.png)."""

from __future__ import annotations

import random
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SRC = cv2.imread(str(ROOT / "assets" / "test_image.png"))
CAR_BOX = (35, 43, 449, 271)  # main car in the sample (YOLOX box)
PLATE_BOX = (307, 187, 387, 210)  # its plate (plate detector box)
SPRITE = SRC[CAR_BOX[1] : CAR_BOX[3], CAR_BOX[0] : CAR_BOX[2]].copy()
PX1, PY1 = PLATE_BOX[0] - CAR_BOX[0], PLATE_BOX[1] - CAR_BOX[1]
PX2, PY2 = PLATE_BOX[2] - CAR_BOX[0], PLATE_BOX[3] - CAR_BOX[1]

TN_DISTRICTS = [f"{i:02d}" for i in range(1, 100)]
LETTERS = "ABCDEFGHJKLMNPRSTUVWXYZ"  # I/O/Q avoided as on real series


def random_tn_plate(rng: random.Random) -> str:
    series = "".join(rng.choice(LETTERS) for _ in range(rng.choice([1, 2, 2, 2])))
    return f"TN{rng.choice(TN_DISTRICTS)}{series}{rng.randint(1, 9999):04d}"


def _split(plate: str) -> tuple[str, str, str, str]:
    i = 2
    d = plate[2:4]
    j = 4
    while j < len(plate) and plate[j].isalpha():
        j += 1
    return plate[:i], d, plate[4:j], plate[j:]


def render_plate(plate: str, two_row: bool = False, scale: int = 4) -> np.ndarray:
    """White plate, black border, black text. Single row ~ 500x110 mm, two-row ~ 285x200 mm."""
    st, d, ser, num = _split(plate)
    if two_row:
        w, h = 285 * scale // 2, 200 * scale // 2
        lines = [f"{st} {d}", f"{ser} {num}"]
    else:
        w, h = 500 * scale // 2, 110 * scale // 2
        lines = [f"{st} {d} {ser} {num}"]
    img = np.full((h, w, 3), 255, np.uint8)
    cv2.rectangle(img, (4, 4), (w - 5, h - 5), (0, 0, 0), 2 * scale // 2)
    font = cv2.FONT_HERSHEY_SIMPLEX
    rows = len(lines)
    for k, text in enumerate(lines):
        target_h = h / rows * 0.62
        fs = target_h / 22
        thick = max(2, int(fs * 2.2))
        (tw, th), _ = cv2.getTextSize(text, font, fs, thick)
        if tw > w * 0.92:
            fs *= w * 0.92 / tw
            thick = max(2, int(fs * 2.2))
            (tw, th), _ = cv2.getTextSize(text, font, fs, thick)
        cy = int(h / rows * (k + 0.5) + th / 2)
        cv2.putText(img, text, ((w - tw) // 2, cy), font, fs, (0, 0, 0), thick, cv2.LINE_AA)
    return img


def car_with_plate(plate: str, two_row: bool = False) -> np.ndarray:
    car = SPRITE.copy()
    pw, ph = PX2 - PX1, PY2 - PY1
    if two_row:  # motorcycle-style plate: taller patch centred on the original plate
        ph2 = int(pw * 200 / 285)
        cy = (PY1 + PY2) // 2
        y1, y2 = max(0, cy - ph2 // 2), min(car.shape[0], cy - ph2 // 2 + ph2)
        patch = cv2.resize(render_plate(plate, True), (pw, y2 - y1), interpolation=cv2.INTER_AREA)
        car[y1:y2, PX1:PX2] = patch
    else:
        x1, x2 = PX1 - 4, PX2 + 4
        patch = cv2.resize(render_plate(plate), (x2 - x1, ph + 2), interpolation=cv2.INTER_AREA)
        car[PY1 - 1 : PY2 + 1, x1:x2] = patch
    return car


def background(w: int = 960, h: int = 540, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    bg = np.full((h, w, 3), 105, np.uint8)
    bg[: h // 3] = (150, 140, 120)  # wall / sky band
    noise = rng.normal(0, 6, bg.shape)
    return np.clip(bg + noise, 0, 255).astype(np.uint8)


def paste(canvas: np.ndarray, sprite: np.ndarray, cx: float, cy: float, scale: float) -> None:
    s = cv2.resize(sprite, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    h, w = s.shape[:2]
    x, y = int(cx - w / 2), int(cy - h / 2)
    H, W = canvas.shape[:2]
    sx1, sy1 = max(0, -x), max(0, -y)
    dx1, dy1 = max(0, x), max(0, y)
    dx2, dy2 = min(W, x + w), min(H, y + h)
    if dx2 <= dx1 or dy2 <= dy1:
        return
    canvas[dy1:dy2, dx1:dx2] = s[sy1 : sy1 + dy2 - dy1, sx1 : sx1 + dx2 - dx1]


# ---- degradations ----------------------------------------------------------------------------
def gaussian_blur(img, sigma):
    return cv2.GaussianBlur(img, (0, 0), sigma)


def motion_blur(img, length):
    k = np.zeros((length, length), np.float32)
    k[length // 2, :] = 1.0 / length
    return cv2.filter2D(img, -1, k)


def low_light(img, factor, noise, seed=0):
    rng = np.random.default_rng(seed)
    dark = img.astype(np.float32) * factor + rng.normal(0, noise, img.shape)
    return np.clip(dark, 0, 255).astype(np.uint8)


def glare(img, strength):
    out = img.astype(np.float32) * 1.0 + strength
    return np.clip(out, 0, 255).astype(np.uint8)


def yaw(img, deg):
    """Rotate the plane about the vertical axis (camera off to one side)."""
    h, w = img.shape[:2]
    f = w * 1.2
    a = np.deg2rad(deg)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    pts = []
    for x, y in src:
        X = (x - w / 2) * np.cos(a)
        Z = f + (x - w / 2) * np.sin(a)
        pts.append([w / 2 + X * f / Z, h / 2 + (y - h / 2) * f / Z])
    M = cv2.getPerspectiveTransform(src, np.float32(pts))
    return cv2.warpPerspective(img, M, (w, h), borderMode=cv2.BORDER_REPLICATE)


def jpeg(img, q):
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)
