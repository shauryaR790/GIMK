from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from ..config import settings


def _order_points(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def _auto_rotate(gray: np.ndarray) -> tuple[np.ndarray, int]:
    """Estimate upright orientation using text-like edge projection."""
    best_angle = 0
    best_score = -1.0
    h, w = gray.shape[:2]
    # Prefer portrait registers; if landscape, try 90° first.
    candidates = [0, 90, 180, 270] if w > h else [0, 180, 90, 270]
    for angle in candidates:
        if angle == 0:
            rotated = gray
        else:
            rotated = _rotate_bound(gray, angle)
        # Score: variance of horizontal projection (lines of writing)
        proj = np.sum(rotated < 180, axis=1).astype(np.float32)
        score = float(np.var(proj))
        # Bonus for portrait after rotation
        rh, rw = rotated.shape[:2]
        if rh >= rw:
            score *= 1.15
        if score > best_score:
            best_score = score
            best_angle = angle
    return _rotate_bound(gray, best_angle) if best_angle else gray, best_angle


def _rotate_bound(image: np.ndarray, angle: int) -> np.ndarray:
    if angle % 360 == 0:
        return image
    if angle % 360 == 90:
        return cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
    if angle % 360 == 180:
        return cv2.rotate(image, cv2.ROTATE_180)
    if angle % 360 == 270:
        return cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return image


def _try_perspective(bgr: np.ndarray) -> np.ndarray:
    """Best-effort document warp; returns original if contour is weak."""
    h, w = bgr.shape[:2]
    scale = 1000 / max(h, w)
    small = cv2.resize(bgr, None, fx=scale, fy=scale) if scale < 1 else bgr.copy()
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blur, 50, 150)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=1)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:8]
    page_contour = None
    for contour in contours:
        peri = cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour, 0.02 * peri, True)
        if len(approx) == 4 and cv2.contourArea(approx) > 0.4 * small.shape[0] * small.shape[1]:
            page_contour = approx.reshape(4, 2).astype("float32")
            break
    if page_contour is None:
        return bgr
    # Map back to full resolution
    page_contour /= scale if scale < 1 else 1.0
    rect = _order_points(page_contour)
    (tl, tr, br, bl) = rect
    width_a = np.linalg.norm(br - bl)
    width_b = np.linalg.norm(tr - tl)
    max_w = int(max(width_a, width_b))
    height_a = np.linalg.norm(tr - br)
    height_b = np.linalg.norm(tl - bl)
    max_h = int(max(height_a, height_b))
    if max_w < 200 or max_h < 200:
        return bgr
    dst = np.array([[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]], dtype="float32")
    matrix = cv2.getPerspectiveTransform(rect, dst)
    return cv2.warpPerspective(bgr, matrix, (max_w, max_h))


def _enhance(bgr: np.ndarray) -> np.ndarray:
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    l2 = clahe.apply(l)
    merged = cv2.merge((l2, a, b))
    enhanced = cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)
    # Mild denoise without destroying ink
    return cv2.bilateralFilter(enhanced, d=5, sigmaColor=40, sigmaSpace=40)


def preprocess_image(src: Path, dest: Path | None = None) -> tuple[Path, dict]:
    dest = dest or (settings.preprocessed_dir / src.name)
    dest.parent.mkdir(parents=True, exist_ok=True)
    bgr = cv2.imread(str(src))
    if bgr is None:
        raise ValueError(f"Could not read image: {src}")
    warped = _try_perspective(bgr)
    gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
    rotated_gray, angle = _auto_rotate(gray)
    # Re-apply color rotate with same angle
    rotated = _rotate_bound(warped, angle)
    enhanced = _enhance(rotated)
    if dest.suffix.lower() not in {".jpg", ".jpeg"}:
        dest = dest.with_suffix(".jpg")
    cv2.imwrite(str(dest), enhanced, [cv2.IMWRITE_JPEG_QUALITY, 88])
    meta = {
        "source": str(src),
        "dest": str(dest),
        "rotation_applied": angle,
        "width": enhanced.shape[1],
        "height": enhanced.shape[0],
    }
    dest.with_suffix(".meta.json").write_text(
        __import__("json").dumps(meta, indent=2),
        encoding="utf-8",
    )
    return dest, meta
