"""Dump purple sticky crops for synthetic-phone Sheet2 members (no OCR)."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import settings  # noqa: E402
from app.services import cv_layout  # noqa: E402

ROSTER = ROOT.parent / "server" / "roster" / "members-roster-2013.json"
DB = ROOT / "data" / "membership.db"
OUT_DIR = ROOT / "output" / "debug_phones" / "stickies"
OUT_JSON = ROOT / "output" / "logs" / "synth_sticky_dump.json"


def digits(value: object) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def norm_no(value: object) -> str:
    d = digits(value)
    return d.lstrip("0") or "0"


def extract_label(upright: np.ndarray):
    h, w = upright.shape[:2]
    roi = upright[0 : int(h * 0.36), int(w * 0.35) : w]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    mask1 = cv2.inRange(hsv, (120, 25, 80), (170, 180, 255))
    mask2 = cv2.inRange(hsv, (140, 20, 90), (179, 160, 255))
    mask = cv2.bitwise_or(mask1, mask2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None, None
    rh, rw = roi.shape[:2]
    best = None
    best_area = 0
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        area = bw * bh
        if area < rh * rw * 0.02 or area > rh * rw * 0.7:
            continue
        if bw < 80 or bh < 40:
            continue
        if area > best_area:
            best_area = area
            best = (x, y, bw, bh)
    if not best:
        return None, None
    x, y, bw, bh = best
    pad = 6
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(rw, x + bw + pad), min(rh, y + bh + pad)
    return roi[y0:y1, x0:x1].copy(), best_area


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    roster = json.loads(ROSTER.read_text(encoding="utf-8"))["members"]
    synth = [
        m
        for m in roster
        if (m.get("syntheticMobile") or str(m.get("mobile") or "").startswith("6900000"))
        and m.get("source") == "Sheet2"
        and norm_no(m.get("gr")) != "0"
    ]
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    rows = []
    for m in sorted(synth, key=lambda r: int(norm_no(r.get("gr")))):
        gr = norm_no(m.get("gr"))
        scan = conn.execute(
            "SELECT page_number, card_index FROM payment_scans WHERE CAST(member_no AS INTEGER)=? AND status='scanned' ORDER BY id DESC LIMIT 1",
            (int(gr),),
        ).fetchone()
        item = {"gr": gr, "member_no": str(gr).zfill(3), "name": m.get("name"), "page": None if not scan else scan["page_number"]}
        if not scan:
            item["status"] = "no_page"
            rows.append(item)
            continue
        page = int(scan["page_number"])
        path = settings.original_dir / f"page_{page:04d}.jpg"
        if not path.exists():
            path = settings.original_dir / f"page_{page:04d}.png"
        bgr = cv2.imread(str(path))
        if bgr is None:
            item["status"] = "missing_image"
            rows.append(item)
            continue
        warped = cv_layout._perspective_warp(bgr)
        oriented, _ = cv_layout.correct_orientation(warped)
        cards = cv_layout.split_cards(oriented)
        saved = []
        for idx, (card, _) in enumerate(cards):
            upright = cv_layout.upright_card_for_grid(card)
            label, area = extract_label(upright)
            if label is None:
                continue
            out = OUT_DIR / f"p{page:04d}_c{idx}_gr{item['member_no']}.jpg"
            # if multiple stickies on page, also keep generic page card crops
            out2 = OUT_DIR / f"p{page:04d}_c{idx}.jpg"
            cv2.imwrite(str(out2), label, [cv2.IMWRITE_JPEG_QUALITY, 92])
            saved.append({"card_index": idx, "path": str(out2), "area": int(area or 0)})
        item["stickies"] = saved
        item["status"] = "dumped" if saved else "no_sticky"
        rows.append(item)
        print(f"{item['member_no']} page {page} stickies={len(saved)} {item['name'][:40]}", flush=True)

    payload = {
        "total": len(rows),
        "dumped": sum(1 for r in rows if r.get("status") == "dumped"),
        "no_sticky": sum(1 for r in rows if r.get("status") == "no_sticky"),
        "no_page": sum(1 for r in rows if r.get("status") == "no_page"),
        "rows": rows,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"done dumped={payload['dumped']} no_sticky={payload['no_sticky']} no_page={payload['no_page']}")


if __name__ == "__main__":
    main()
