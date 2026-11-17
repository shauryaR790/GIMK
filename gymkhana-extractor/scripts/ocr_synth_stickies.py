"""OCR phones from purple sticky labels on register cards for synthetic-phone members."""
from __future__ import annotations

import json
import re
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
POS_DB = ROOT.parent / "data" / "habsos.db"
DB = ROOT / "data" / "membership.db"
OUT_DIR = ROOT / "output" / "debug_phones" / "stickies"
OUT_JSON = ROOT / "output" / "logs" / "synth_sticky_ocr.json"
APPLY = "--apply" in sys.argv

_READER = None


def digits(value: object) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def norm_no(value: object) -> str:
    d = digits(value)
    return d.lstrip("0") or "0"


def normalize_mobile(value: object) -> str:
    raw = digits(value)
    if raw.startswith("91") and len(raw) == 12:
        raw = raw[2:]
    if len(raw) != 10:
        return ""
    # Gujarat roster mobiles are overwhelmingly 9…; allow 8/7 too but reject date mush.
    if not raw.startswith(("6", "7", "8", "9")):
        return ""
    if raw.startswith("6900000"):
        return ""
    if re.match(r"^[6-9](?:20|19)\d{7}$", raw):
        return ""
    if "202" in raw[1:6] or "201" in raw[1:6] or "200" in raw[1:6]:
        return ""
    # reject ascending/repeating garbage
    if len(set(raw)) <= 3:
        return ""
    return raw


def extract_label(upright: np.ndarray) -> np.ndarray | None:
    """Isolate the purple/pink typed sticky on the card header."""
    h, w = upright.shape[:2]
    roi = upright[0 : int(h * 0.36), int(w * 0.35) : w]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    # purple / lavender stickies
    mask1 = cv2.inRange(hsv, (120, 25, 80), (170, 180, 255))
    # pink / magenta stickies
    mask2 = cv2.inRange(hsv, (140, 20, 90), (179, 160, 255))
    mask = cv2.bitwise_or(mask1, mask2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    # largest blob that looks label-sized
    best = None
    best_area = 0
    rh, rw = roi.shape[:2]
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        area = bw * bh
        if area < (rh * rw * 0.02) or area > (rh * rw * 0.7):
            continue
        if bw < 80 or bh < 40:
            continue
        if area > best_area:
            best_area = area
            best = (x, y, bw, bh)
    if not best:
        return None
    x, y, bw, bh = best
    pad = 6
    x0 = max(0, x - pad)
    y0 = max(0, y - pad)
    x1 = min(rw, x + bw + pad)
    y1 = min(rh, y + bh + pad)
    return roi[y0:y1, x0:x1].copy()


def ocr_text(img: np.ndarray) -> str:
    global _READER
    import easyocr

    if _READER is None:
        _READER = easyocr.Reader(["en"], gpu=False, verbose=False)
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    # upsample small stickies
    h, w = rgb.shape[:2]
    if max(h, w) < 700:
        scale = 700 / max(h, w)
        rgb = cv2.resize(rgb, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)
    lines = _READER.readtext(rgb, detail=0, paragraph=False)
    return "\n".join(str(x) for x in lines)


def extract_mobiles(text: str) -> list[str]:
    found = []
    compact_lines = [re.sub(r"[^\d]", "", line) for line in text.splitlines()]
    # prefer whole-line 10-digit mobiles
    for line in compact_lines:
        if len(line) == 10:
            mob = normalize_mobile(line)
            if mob and mob not in found:
                found.append(mob)
    for hit in re.findall(r"(?<!\d)(?:\+91[-\s]?)?([6-9]\d{9})(?!\d)", text.replace(" ", "").replace("\n", "")):
        mob = normalize_mobile(hit)
        if mob and mob not in found:
            found.append(mob)
    return found


def extract_landlines(text: str) -> list[str]:
    found = []
    for hit in re.findall(r"(?<!\d)(232\d{5})(?!\d)", text.replace(" ", "")):
        if hit not in found:
            found.append(hit)
    return found


def load_page(page: int):
    for ext in (".jpg", ".png"):
        path = settings.original_dir / f"page_{page:04d}{ext}"
        if path.exists():
            bgr = cv2.imread(str(path))
            if bgr is not None:
                return bgr
    return None


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    roster_data = json.loads(ROSTER.read_text(encoding="utf-8"))
    roster = roster_data["members"] if isinstance(roster_data, dict) else roster_data
    used = {
        digits(m.get("mobile"))
        for m in roster
        if digits(m.get("mobile")) and not str(m.get("mobile")).startswith("6900000")
    }
    synth = [
        m
        for m in roster
        if (m.get("syntheticMobile") or str(m.get("mobile") or "").startswith("6900000"))
        and m.get("source") == "Sheet2"
        and norm_no(m.get("gr")) != "0"
    ]
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row

    results = []
    found = []
    landline_only = []
    blank = []
    no_page = []
    no_sticky = []

    for m in sorted(synth, key=lambda row: int(norm_no(row.get("gr")))):
        gr = norm_no(m.get("gr"))
        scan = conn.execute(
            """
            SELECT page_number, card_index FROM payment_scans
            WHERE CAST(member_no AS INTEGER)=? AND status='scanned'
            ORDER BY id DESC LIMIT 1
            """,
            (int(gr),),
        ).fetchone()
        item = {
            "gr": gr,
            "member_no": str(gr).zfill(3),
            "name": m.get("name"),
            "roster_mobile": m.get("mobile"),
            "page": None if not scan else scan["page_number"],
        }
        if not scan:
            item["status"] = "no_page"
            no_page.append(item)
            results.append(item)
            continue

        page = int(scan["page_number"])
        bgr = load_page(page)
        if bgr is None:
            item["status"] = "missing_image"
            results.append(item)
            continue

        warped = cv_layout._perspective_warp(bgr)
        oriented, _ = cv_layout.correct_orientation(warped)
        cards = cv_layout.split_cards(oriented)

        best = None
        for idx, (card, _) in enumerate(cards):
            upright = cv_layout.upright_card_for_grid(card)
            label = extract_label(upright)
            if label is None:
                continue
            text = ocr_text(label)
            score = 0
            if re.search(rf"(?<!\d)0*{re.escape(gr)}(?!\d)", text.replace(" ", "")):
                score += 5
            name_bits = [p for p in re.split(r"[^A-Za-z]+", str(m.get("name") or "")) if len(p) >= 3]
            for bit in name_bits[:3]:
                if bit.lower() in text.lower():
                    score += 2
            mobiles = extract_mobiles(text)
            lands = extract_landlines(text)
            cand = {
                "idx": idx,
                "label": label,
                "text": text,
                "mobiles": mobiles,
                "lands": lands,
                "score": score + (3 if mobiles else 0) + (1 if lands else 0),
            }
            if best is None or cand["score"] > best["score"]:
                best = cand

        if best is None:
            item["status"] = "no_sticky"
            no_sticky.append(item)
            results.append(item)
            print(f"NO_STICKY {item['member_no']} {item['name'][:40]}", flush=True)
            continue

        crop_path = OUT_DIR / f"p{page:04d}_c{best['idx']}_gr{item['member_no']}.jpg"
        cv2.imwrite(str(crop_path), best["label"], [cv2.IMWRITE_JPEG_QUALITY, 92])
        item.update(
            {
                "card_index_used": best["idx"],
                "crop": str(crop_path),
                "ocr_text": best["text"].strip()[:500],
                "mobiles": best["mobiles"],
                "landlines": best["lands"],
                "match_score": best["score"],
            }
        )
        usable = [x for x in best["mobiles"] if x not in used]
        # Prefer 9… numbers when multiple
        usable.sort(key=lambda n: (0 if n.startswith("9") else 1, n))
        if usable and best["score"] >= 2:
            item["status"] = "mobile_found"
            item["chosen_mobile"] = usable[0]
            used.add(usable[0])
            found.append(item)
            print(f"MOBILE {item['member_no']} {item['name'][:35]} -> {usable[0]}  text={best['text'][:80]!r}", flush=True)
        elif best["lands"]:
            item["status"] = "landline_only"
            item["chosen_landline"] = best["lands"][0]
            landline_only.append(item)
            print(f"LANDLINE {item['member_no']} {item['name'][:35]} -> {best['lands'][0]}", flush=True)
        else:
            item["status"] = "no_phone_on_sticky"
            blank.append(item)
            print(f"NONE {item['member_no']} {item['name'][:35]} text={best['text'][:90]!r}", flush=True)
        results.append(item)

    payload = {
        "total": len(results),
        "mobile_found": len(found),
        "landline_only": len(landline_only),
        "no_phone_on_sticky": len(blank),
        "no_sticky": len(no_sticky),
        "no_page": len(no_page),
        "found": found,
        "landline_only_rows": landline_only,
        "blank_rows": blank,
        "no_sticky_rows": no_sticky,
        "no_page_rows": no_page,
        "results": results,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"done mobile_found={len(found)} landline_only={len(landline_only)} "
        f"blank={len(blank)} no_sticky={len(no_sticky)} no_page={len(no_page)}"
    )
    print("wrote", OUT_JSON)

    if APPLY and found:
        by_key = {
            ("Sheet2", norm_no(row.get("gr")), str(row.get("name") or "").strip()): row
            for row in roster
            if row.get("source") == "Sheet2"
        }
        pos = sqlite3.connect(POS_DB)
        n_roster = n_pos = 0
        for row in found:
            member = by_key.get(("Sheet2", row["gr"], str(row["name"]).strip()))
            if not member:
                continue
            old = digits(member.get("mobile"))
            mobile = row["chosen_mobile"]
            member["mobile"] = mobile
            member["syntheticMobile"] = False
            notes = str(member.get("notes") or "")
            notes = notes.replace("Phone missing in roster · ", "").replace("Phone missing in roster", "")
            notes = (notes + f" · Mobile no.={mobile} (from register sticky)").strip(" ·")
            member["notes"] = notes
            n_roster += 1
            n_pos += pos.execute(
                "UPDATE customers SET mobile=?, notes=REPLACE(REPLACE(IFNULL(notes,''),'Phone missing in roster · ',''),'Phone missing in roster','') WHERE mobile=? AND name=?",
                (mobile, old, row["name"]),
            ).rowcount
        if isinstance(roster_data, dict):
            roster_data["members"] = roster
            ROSTER.write_text(json.dumps(roster_data, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            ROSTER.write_text(json.dumps(roster, ensure_ascii=False, indent=2), encoding="utf-8")
        pos.commit()
        print(f"applied roster={n_roster} pos={n_pos}")
    elif found:
        print("mobiles found but not applied (pass --apply to write)")


if __name__ == "__main__":
    main()
