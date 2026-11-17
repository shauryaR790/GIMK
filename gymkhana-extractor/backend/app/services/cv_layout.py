"""OpenCV layout: orientation, card split, grid lines, field/cell crops. No AI."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import cv2
import numpy as np

MONTH_LABELS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


@dataclass
class BBox:
    x: int
    y: int
    w: int
    h: int

    def as_tuple(self) -> tuple[int, int, int, int]:
        return self.x, self.y, self.w, self.h

    def clip(self, width: int, height: int) -> "BBox":
        x = max(0, min(self.x, width - 1))
        y = max(0, min(self.y, height - 1))
        w = max(1, min(self.w, width - x))
        h = max(1, min(self.h, height - y))
        return BBox(x, y, w, h)


@dataclass
class CardLayout:
    card_index: int
    bbox: BBox
    member_no_box: BBox | None
    name_box: BBox | None
    phone_box: BBox | None
    grid_box: BBox | None
    year_headers: list[int]
    month_rows: list[int]  # 1..12
    cells: list[dict]  # {month, year, bbox}


@dataclass
class PageLayout:
    page_number: int
    width: int
    height: int
    rotation_applied: int
    cards: list[CardLayout]
    debug_paths: dict[str, str]


def _rotate(bgr: np.ndarray, angle: int) -> np.ndarray:
    if angle % 360 == 0:
        return bgr
    if angle % 360 == 90:
        return cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE)
    if angle % 360 == 180:
        return cv2.rotate(bgr, cv2.ROTATE_180)
    if angle % 360 == 270:
        return cv2.rotate(bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return bgr


def _score_upright(gray: np.ndarray) -> float:
    """Prefer orientations where header band (top) has red ink / dense print."""
    h, w = gray.shape[:2]
    top = gray[: max(1, h // 4), :]
    bottom = gray[h - max(1, h // 4) :, :]
    # Dark-pixel density in top vs bottom (titles/stickers usually top when upright)
    top_dark = float(np.mean(top < 140))
    bot_dark = float(np.mean(bottom < 140))
    proj = np.sum(gray < 160, axis=1).astype(np.float32)
    return float(np.var(proj)) + 50.0 * (top_dark - bot_dark)


def correct_orientation(bgr: np.ndarray) -> tuple[np.ndarray, int]:
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    best_a, best_s = 0, -1e18
    for angle in (0, 90, 180, 270):
        g = _rotate(gray, angle) if angle else gray
        s = _score_upright(g)
        # mild preference for portrait cards
        gh, gw = g.shape[:2]
        if gh >= gw:
            s *= 1.05
        if s > best_s:
            best_s, best_a = s, angle
    return (_rotate(bgr, best_a) if best_a else bgr), best_a


def _perspective_warp(bgr: np.ndarray) -> np.ndarray:
    h, w = bgr.shape[:2]
    scale = 1000 / max(h, w)
    small = cv2.resize(bgr, None, fx=scale, fy=scale) if scale < 1 else bgr.copy()
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 50, 150)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=1)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    page = None
    for c in sorted(contours, key=cv2.contourArea, reverse=True)[:10]:
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.02 * peri, True)
        if len(approx) == 4 and cv2.contourArea(approx) > 0.35 * small.shape[0] * small.shape[1]:
            page = approx.reshape(4, 2).astype("float32")
            break
    if page is None:
        return bgr
    page = page / (scale if scale < 1 else 1.0)
    s = page.sum(axis=1)
    diff = np.diff(page, axis=1)
    rect = np.zeros((4, 2), dtype="float32")
    rect[0] = page[np.argmin(s)]
    rect[2] = page[np.argmax(s)]
    rect[1] = page[np.argmin(diff)]
    rect[3] = page[np.argmax(diff)]
    (tl, tr, br, bl) = rect
    mw = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
    mh = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
    if mw < 200 or mh < 200:
        return bgr
    dst = np.array([[0, 0], [mw - 1, 0], [mw - 1, mh - 1], [0, mh - 1]], dtype="float32")
    return cv2.warpPerspective(bgr, cv2.getPerspectiveTransform(rect, dst), (mw, mh))


def upright_card_for_grid(card: np.ndarray) -> np.ndarray:
    """Pick rotation where title/M.No are on top and payment grid is below."""
    best_img = card
    best_score = -1e18
    for angle in (0, 90, 180, 270):
        rot = _rotate(card, angle) if angle else card
        h, w = rot.shape[:2]
        grid, ys, xs, _years, _months = detect_grid(rot)
        score = float(len(ys) * 2 + len(xs) * 3)
        if grid is not None:
            score += 40.0
            # CRITICAL: grid must sit in lower/mid card, not in the header band
            grid_top_frac = grid.y / max(h, 1)
            if grid_top_frac >= 0.28:
                score += 80.0 + 40.0 * min(grid_top_frac, 0.55)
            elif grid_top_frac < 0.12:
                score -= 100.0  # upside-down / sideways — grid at "top"
            else:
                score -= 20.0
            # Grid should be tall (month rows), not a thin strip
            if grid.h / max(h, 1) >= 0.45:
                score += 35.0
        # Horizontal ink variance: upright pages have strong row structure mid-card
        gray = cv2.cvtColor(rot, cv2.COLOR_BGR2GRAY)
        mid = gray[int(h * 0.35) : int(h * 0.95), :]
        if mid.size:
            row_ink = np.sum(mid < 150, axis=1).astype(np.float32)
            score += min(float(np.var(row_ink)) / 20000.0, 40.0)
        # Header band should NOT be dominated by dense grid lines
        top = gray[: max(1, int(h * 0.22)), :]
        top_line_density = float(np.mean(np.sum(top < 120, axis=1) > w * 0.35))
        score -= top_line_density * 60.0
        mno = detect_red_mno_box(rot)
        if mno and mno.y < h * 0.28 and mno.x > w * 0.5 and mno.h < h * 0.18:
            score += 30.0
        # Register cards are always portrait when upright — hard gate
        if h >= int(w * 1.05):
            score += 250.0
        else:
            score -= 400.0  # never prefer landscape/sideways
        if score > best_score:
            best_score = score
            best_img = rot
    return best_img


def split_cards(bgr: np.ndarray) -> list[tuple[np.ndarray, BBox]]:
    """Split open-book spreads into individual card images + global bboxes."""
    h, w = bgr.shape[:2]
    if w >= h * 1.15:
        mid = w // 2
        boxes = [(0, 0, mid, h), (mid, 0, w - mid, h)]
    elif h >= w * 1.35:
        mid = h // 2
        boxes = [(0, 0, w, mid), (0, mid, w, h - mid)]
    else:
        boxes = [(0, 0, w, h)]
    out: list[tuple[np.ndarray, BBox]] = []
    for x, y, bw, bh in boxes:
        crop = bgr[y : y + bh, x : x + bw]
        upright = upright_card_for_grid(crop)
        out.append((upright, BBox(x, y, bw, bh)))
    return out


def _line_positions(mask: np.ndarray, axis: int, min_gap: int = 8) -> list[int]:
    """axis=0 → horizontal line y positions; axis=1 → vertical line x positions."""
    proj = np.sum(mask > 0, axis=1 - axis).astype(np.float32)
    thresh = max(5.0, float(np.percentile(proj[proj > 0], 70))) if np.any(proj > 0) else 1e9
    peaks = np.where(proj >= thresh)[0]
    if peaks.size == 0:
        return []
    groups: list[list[int]] = [[int(peaks[0])]]
    for p in peaks[1:]:
        if int(p) - groups[-1][-1] <= min_gap:
            groups[-1].append(int(p))
        else:
            groups.append([int(p)])
    return [int(np.mean(g)) for g in groups]


def detect_grid(card: np.ndarray) -> tuple[BBox | None, list[int], list[int], list[int], list[int]]:
    """
    Returns grid_bbox, row_ys (including borders), col_xs, year guesses (len=n_cols-1), month indices.
    Years default to 2024.. based on column count when OCR of headers is unavailable.
    """
    h, w = card.shape[:2]
    gray = cv2.cvtColor(card, cv2.COLOR_BGR2GRAY)
    # Focus on lower 70% where Memorandum grid usually sits
    y0 = int(h * 0.28)
    roi = gray[y0:h, :]
    bw = cv2.adaptiveThreshold(roi, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 9)
    horiz = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(25, w // 25), 1)))
    vert = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(25, h // 30))))
    ys = [y0 + y for y in _line_positions(horiz, axis=0, min_gap=max(4, h // 200))]
    xs = _line_positions(vert, axis=1, min_gap=max(4, w // 200))
    # Need ~13 horizontal lines for 12 months, ~6 vertical for 5 years
    if len(ys) < 8 or len(xs) < 4:
        return None, [], [], [], []
    # Keep densest consecutive band of ~13 horizontals
    ys = sorted(ys)
    xs = sorted(xs)
    # Trim outliers near image edges
    ys = [y for y in ys if y0 + 5 < y < h - 5]
    xs = [x for x in xs if 5 < x < w - 5]
    if len(ys) < 8 or len(xs) < 4:
        return None, [], [], [], []
    grid = BBox(xs[0], ys[0], xs[-1] - xs[0], ys[-1] - ys[0])
    n_rows = len(ys) - 1
    n_cols = len(xs) - 1
    # Map rows to months: if ~12 rows use 1..12; else truncate/pad
    if n_rows >= 12:
        # use 12 largest spacings group from top
        ys12 = ys[:13] if len(ys) >= 13 else ys
        months = list(range(1, len(ys12)))
        row_ys = ys12
    else:
        row_ys = ys
        months = list(range(1, n_rows + 1))
    # Year columns: drop leftmost label column if first gap is narrow-ish label
    col_xs = xs
    year_count = len(col_xs) - 1
    # Often first column is month labels — if first cell much narrower, drop it
    if year_count >= 6:
        widths = [col_xs[i + 1] - col_xs[i] for i in range(len(col_xs) - 1)]
        if widths[0] < 0.55 * float(np.median(widths[1:])):
            col_xs = col_xs[1:]
            year_count = len(col_xs) - 1
    base_year = 2024
    years = [base_year + i for i in range(max(0, year_count))]
    return grid, row_ys, col_xs, years, months[: len(row_ys) - 1]


def detect_red_mno_box(card: np.ndarray) -> BBox | None:
    """Find printed red M.No stamp. Rejects payment arrows / purple stickers."""
    h, w = card.shape[:2]
    hsv = cv2.cvtColor(card, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (0, 70, 70), (12, 255, 255)) | cv2.inRange(hsv, (168, 70, 70), (180, 255, 255))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=2)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    best_score = -1.0
    for c in contours:
        x, y, bw, bh = cv2.boundingRect(c)
        area = bw * bh
        # Stamp lives upper-right; ignore lower grid / ink
        if y > h * 0.35:
            continue
        if x + bw < w * 0.45:
            continue
        if area < 200 or area > w * h * 0.04:
            continue
        aspect = bw / max(bh, 1)
        # Stamp is wide-ish rectangle; reject tall thin arrows (h >> w)
        if aspect < 0.7 or aspect > 4.5:
            continue
        if bh > h * 0.22:
            continue
        # Prefer upper-right compact boxes
        score = area + (x / w) * 5000 + max(0, 0.25 - y / h) * 8000
        if score > best_score:
            best_score = score
            best = BBox(x, y, bw, bh)
    if best is None:
        return BBox(int(w * 0.68), int(h * 0.01), int(w * 0.30), int(h * 0.14)).clip(w, h)
    pad = 6
    return BBox(best.x - pad, best.y - pad, best.w + 2 * pad, best.h + 2 * pad).clip(w, h)


def header_mno_band(card: np.ndarray) -> np.ndarray:
    """Top band of card where M.No stamp / sticky note lives — more reliable than red-only crop."""
    h, w = card.shape[:2]
    top = max(40, int(h * 0.30))
    return card[0:top, 0:w].copy()


def detect_header_fields(card: np.ndarray, mno: BBox | None) -> tuple[BBox, BBox]:
    """Approximate name/address and phone bands under the title, left of M.No."""
    h, w = card.shape[:2]
    top = int(h * 0.02)
    bottom = int(h * 0.28)
    right = (mno.x - 8) if mno else int(w * 0.75)
    name = BBox(int(w * 0.04), top, max(20, right - int(w * 0.04)), max(20, int((bottom - top) * 0.7))).clip(w, h)
    phone = BBox(name.x, name.y + name.h, name.w, max(20, bottom - (name.y + name.h))).clip(w, h)
    return name, phone


def ink_ratio(img: np.ndarray, bbox: BBox) -> float:
    """Fraction of dark handwriting pixels, ignoring printed grid-line borders."""
    x, y, w, h = bbox.clip(img.shape[1], img.shape[0]).as_tuple()
    crop = img[y : y + h, x : x + w]
    if crop.size == 0:
        return 0.0
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    # Shrink inward so grid lines at cell borders don't count as ink
    pad_y = max(1, h // 8)
    pad_x = max(1, w // 8)
    if h > pad_y * 2 and w > pad_x * 2:
        gray = gray[pad_y : h - pad_y, pad_x : w - pad_x]
    # Blue/black pen is darker than paper; keep threshold conservative
    dark = gray < 125
    return float(np.mean(dark))


def build_cells(row_ys: list[int], col_xs: list[int], years: list[int], months: list[int]) -> list[dict]:
    cells = []
    for ri, month in enumerate(months):
        if ri + 1 >= len(row_ys):
            break
        for ci, year in enumerate(years):
            if ci + 1 >= len(col_xs):
                break
            x0, x1 = col_xs[ci], col_xs[ci + 1]
            y0, y1 = row_ys[ri], row_ys[ri + 1]
            cells.append(
                {
                    "month": month,
                    "year": year,
                    "bbox": BBox(x0 + 1, y0 + 1, max(1, x1 - x0 - 2), max(1, y1 - y0 - 2)),
                }
            )
    return cells


def analyze_page(page_number: int, image_path: Path, out_dir: Path) -> PageLayout:
    out_dir.mkdir(parents=True, exist_ok=True)
    bgr = cv2.imread(str(image_path))
    if bgr is None:
        raise ValueError(f"Cannot read {image_path}")
    warped = _perspective_warp(bgr)
    oriented, rot = correct_orientation(warped)
    cards_raw = split_cards(oriented)
    debug = {}
    overview = oriented.copy()
    card_layouts: list[CardLayout] = []

    for idx, (card_img, global_box) in enumerate(cards_raw):
        # Save upright card
        card_path = out_dir / f"page_{page_number:04d}_card{idx}.jpg"
        cv2.imwrite(str(card_path), card_img, [cv2.IMWRITE_JPEG_QUALITY, 90])
        mno = detect_red_mno_box(card_img)
        name_box, phone_box = detect_header_fields(card_img, mno)
        grid, row_ys, col_xs, years, months = detect_grid(card_img)
        cells = build_cells(row_ys, col_xs, years, months) if grid else []

        # Debug overlay
        dbg = card_img.copy()
        for box, color in (
            (mno, (0, 0, 255)),
            (name_box, (255, 128, 0)),
            (phone_box, (0, 128, 255)),
            (grid, (0, 255, 0)),
        ):
            if box:
                x, y, w, h = box.as_tuple()
                cv2.rectangle(dbg, (x, y), (x + w, y + h), color, 2)
        for cell in cells:
            b: BBox = cell["bbox"]
            cv2.rectangle(dbg, (b.x, b.y), (b.x + b.w, b.y + b.h), (180, 180, 0), 1)
        dbg_path = out_dir / f"page_{page_number:04d}_card{idx}_debug.jpg"
        cv2.imwrite(str(dbg_path), dbg, [cv2.IMWRITE_JPEG_QUALITY, 85])
        debug[f"card{idx}"] = str(card_path)
        debug[f"card{idx}_debug"] = str(dbg_path)

        card_layouts.append(
            CardLayout(
                card_index=idx,
                bbox=global_box,
                member_no_box=mno,
                name_box=name_box,
                phone_box=phone_box,
                grid_box=grid,
                year_headers=years,
                month_rows=months,
                cells=[{"month": c["month"], "year": c["year"], "bbox": asdict(c["bbox"])} for c in cells],
            )
        )

    overview_path = out_dir / f"page_{page_number:04d}_overview.jpg"
    cv2.imwrite(str(overview_path), overview, [cv2.IMWRITE_JPEG_QUALITY, 85])
    debug["overview"] = str(overview_path)
    layout = PageLayout(
        page_number=page_number,
        width=oriented.shape[1],
        height=oriented.shape[0],
        rotation_applied=rot,
        cards=card_layouts,
        debug_paths=debug,
    )
    (out_dir / f"page_{page_number:04d}_layout.json").write_text(
        json.dumps(
            {
                "page_number": page_number,
                "width": layout.width,
                "height": layout.height,
                "rotation_applied": rot,
                "cards": [
                    {
                        **{k: v for k, v in asdict(c).items() if k != "cells"},
                        "member_no_box": asdict(c.member_no_box) if c.member_no_box else None,
                        "name_box": asdict(c.name_box) if c.name_box else None,
                        "phone_box": asdict(c.phone_box) if c.phone_box else None,
                        "grid_box": asdict(c.grid_box) if c.grid_box else None,
                        "cells": c.cells,
                    }
                    for c in card_layouts
                ],
                "debug_paths": debug,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return layout


def crop_box(img: np.ndarray, box: BBox | dict) -> np.ndarray:
    if isinstance(box, dict):
        box = BBox(**box)
    b = box.clip(img.shape[1], img.shape[0])
    return img[b.y : b.y + b.h, b.x : b.x + b.w].copy()
