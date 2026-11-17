"""For Sheet2 members with synthetic 6900… phones: inspect PDF card phone band, OCR if ink."""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

import cv2
from openai import OpenAI
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import settings  # noqa: E402
from app.services import cv_layout  # noqa: E402
from app.services.cost import tokens_to_usd  # noqa: E402

ROSTER = ROOT.parent / "server" / "roster" / "members-roster-2013.json"
POS_DB = ROOT.parent / "data" / "habsos.db"
DB = ROOT / "data" / "membership.db"
OUT = ROOT / "output" / "logs" / "synth_phone_scan.json"
CROPS = ROOT / "output" / "debug_phones"
INK_EMPTY = 0.012

PHONE_SYSTEM = """Read ONLY the member mobile / phone number from this Gymkhana register card crop.

Return:
- mobile: 10-digit Indian mobile if clearly written (6-9xxxxxxxxx). Prefer mobile over landline.
- landline: city landline if present (optional).
- blank: true if no phone digits are visible.
Never invent. Unreadable → mobile null, blank false, uncertain true.
"""


class PhoneResult(BaseModel):
    mobile: str | None = None
    landline: str | None = None
    blank: bool = False
    confidence: float | None = Field(default=None, ge=0, le=1)
    uncertain: bool = False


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
    if not raw.startswith(("6", "7", "8", "9")):
        return ""
    if raw.startswith("6900000"):
        return ""
    if re.match(r"^[6-9](?:20|19)\d{7}$", raw):
        return ""
    if "202" in raw[1:6] or "201" in raw[1:6]:
        return ""
    return raw


def load_page(page: int):
    for ext in (".jpg", ".png"):
        path = settings.original_dir / f"page_{page:04d}{ext}"
        if path.exists():
            bgr = cv2.imread(str(path))
            if bgr is not None:
                return bgr, path
    return None, None


def phone_crop_from_card(card_bgr):
    upright = cv_layout.upright_card_for_grid(card_bgr)
    h, w = upright.shape[:2]
    # Contact strip: left header under title (name/address/phones), left of M.No stamp.
    # Broader than phone_box alone so handwritten mobiles aren't clipped.
    y0 = int(h * 0.08)
    y1 = int(h * 0.34)
    x0 = int(w * 0.03)
    x1 = int(w * 0.72)
    crop = upright[y0:y1, x0:x1].copy()
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    ink = float((gray < 125).mean())
    return crop, ink, upright


def b64(img, max_edge=700) -> str:
    h, w = img.shape[:2]
    scale = min(1.0, max_edge / max(h, w))
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)))
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise ValueError("encode failed")
    return base64.b64encode(buf.tobytes()).decode("ascii")


def targets() -> list[dict]:
    roster = json.loads(ROSTER.read_text(encoding="utf-8"))["members"]
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    rows = []
    for m in roster:
        if not (m.get("syntheticMobile") or str(m.get("mobile") or "").startswith("6900000")):
            continue
        if m.get("source") != "Sheet2":
            continue
        gr = norm_no(m.get("gr"))
        if gr == "0":
            continue
        scan = conn.execute(
            """
            SELECT page_number, card_index FROM payment_scans
            WHERE CAST(member_no AS INTEGER)=? AND status='scanned'
            ORDER BY id DESC LIMIT 1
            """,
            (int(gr),),
        ).fetchone()
        rows.append(
            {
                "gr": gr,
                "member_no": str(gr).zfill(3),
                "name": m.get("name"),
                "roster_mobile": m.get("mobile"),
                "page": None if not scan else scan["page_number"],
                "card_index": None if not scan else scan["card_index"],
            }
        )
    return rows


def survey(rows: list[dict]) -> dict:
    CROPS.mkdir(parents=True, exist_ok=True)
    results = []
    for row in rows:
        item = {**row, "status": "no_page", "ink": None, "crop": None}
        if not row["page"]:
            results.append(item)
            continue
        page_bgr, path = load_page(int(row["page"]))
        if page_bgr is None:
            item["status"] = "missing_image"
            results.append(item)
            continue
        warped = cv_layout._perspective_warp(page_bgr)
        oriented, _ = cv_layout.correct_orientation(warped)
        cards = cv_layout.split_cards(oriented)
        idx = int(row["card_index"] or 0)
        if idx >= len(cards):
            item["status"] = "bad_card_index"
            item["cards"] = len(cards)
            results.append(item)
            continue
        card, _ = cards[idx]
        crop, ink, _ = phone_crop_from_card(card)
        rel = CROPS / f"p{int(row['page']):04d}_c{idx}_gr{row['member_no']}.jpg"
        cv2.imwrite(str(rel), crop, [cv2.IMWRITE_JPEG_QUALITY, 92])
        item["ink"] = round(ink, 4)
        item["crop"] = str(rel)
        item["status"] = "blank" if ink < INK_EMPTY else "has_ink"
        results.append(item)
        print(f"{row['member_no']} page {row['page']} ink={ink:.4f} {item['status']} {row['name'][:40]}", flush=True)
    summary = {
        "total": len(results),
        "has_ink": sum(1 for r in results if r["status"] == "has_ink"),
        "blank": sum(1 for r in results if r["status"] == "blank"),
        "no_page": sum(1 for r in results if r["status"] == "no_page"),
        "other": sum(1 for r in results if r["status"] not in ("has_ink", "blank", "no_page")),
        "results": results,
    }
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"total={summary['total']} has_ink={summary['has_ink']} blank={summary['blank']} "
        f"no_page={summary['no_page']} other={summary['other']}"
    )
    return summary


def ocr_phones(summary: dict, spend_limit: float, limit: int | None) -> dict:
    client = OpenAI(api_key=settings.openai_api_key)
    model = settings.openai_vision_model
    spent = 0.0
    used = {
        digits(m.get("mobile"))
        for m in json.loads(ROSTER.read_text(encoding="utf-8"))["members"]
        if digits(m.get("mobile")) and not str(m.get("mobile")).startswith("6900000")
    }
    todo = [r for r in summary["results"] if r["status"] == "has_ink" and r.get("crop")]
    if limit:
        todo = todo[:limit]
    found = []
    blank = []
    failed = []
    for row in todo:
        if spent >= spend_limit:
            print(f"spend limit {spend_limit} reached", flush=True)
            break
        img = cv2.imread(row["crop"])
        if img is None:
            failed.append({**row, "error": "crop missing"})
            continue
        schema = PhoneResult.model_json_schema()
        # simplify required for strict mode
        schema["additionalProperties"] = False
        schema["required"] = list((schema.get("properties") or {}).keys())
        resp = client.chat.completions.create(
            model=model,
            temperature=0,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "phone_result", "strict": True, "schema": schema},
            },
            messages=[
                {"role": "system", "content": PHONE_SYSTEM},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": f"M.No {row['member_no']} · {row['name']}"},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{b64(img)}", "detail": "high"},
                        },
                    ],
                },
            ],
        )
        usage = resp.usage
        cost = tokens_to_usd(usage.prompt_tokens if usage else 0, usage.completion_tokens if usage else 0)
        spent += cost
        raw = resp.choices[0].message.content or "{}"
        try:
            parsed = PhoneResult.model_validate_json(raw)
        except Exception:
            parsed = PhoneResult(uncertain=True)
        mobile = normalize_mobile(parsed.mobile)
        item = {
            **row,
            "ocr_mobile": mobile or None,
            "ocr_landline": parsed.landline,
            "ocr_blank": parsed.blank,
            "ocr_uncertain": parsed.uncertain,
            "confidence": parsed.confidence,
            "cost_usd": cost,
            "raw": parsed.model_dump(),
        }
        if mobile and mobile not in used:
            found.append(item)
            used.add(mobile)
            print(f"FOUND {row['member_no']} {row['name'][:30]} -> {mobile} (${spent:.3f})", flush=True)
        elif parsed.blank or not mobile:
            blank.append(item)
            print(f"BLANK {row['member_no']} {row['name'][:30]} (${spent:.3f})", flush=True)
        else:
            item["skip_reason"] = "duplicate_or_invalid"
            failed.append(item)
            print(f"SKIP {row['member_no']} raw={parsed.mobile} (${spent:.3f})", flush=True)

    payload = {
        **summary,
        "ocr": {
            "spent_usd": round(spent, 4),
            "found": found,
            "blank": blank,
            "failed": failed,
            "remaining_has_ink": max(0, summary["has_ink"] - len(found) - len(blank) - len(failed)),
        },
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"OCR done spent=${spent:.4f} found={len(found)} blank={len(blank)} failed={len(failed)}"
    )
    return payload


def apply(payload: dict) -> None:
    found = ((payload.get("ocr") or {}).get("found")) or []
    if not found:
        print("nothing to apply")
        return
    roster_data = json.loads(ROSTER.read_text(encoding="utf-8"))
    members = roster_data["members"]
    by_key = {
        ("Sheet2", norm_no(m.get("gr")), str(m.get("name") or "").strip()): m
        for m in members
        if m.get("source") == "Sheet2"
    }
    pos = sqlite3.connect(POS_DB)
    n_roster = n_pos = 0
    for row in found:
        mobile = row.get("ocr_mobile")
        if not mobile:
            continue
        member = by_key.get(("Sheet2", row["gr"], str(row["name"]).strip()))
        if not member:
            continue
        old = digits(member.get("mobile"))
        member["mobile"] = mobile
        member["syntheticMobile"] = False
        notes = str(member.get("notes") or "")
        notes = notes.replace("Phone missing in roster · ", "").replace("Phone missing in roster", "")
        if f"Mobile no.={old}" in notes:
            notes = notes.replace(f"Mobile no.={old}", f"Mobile no.={mobile}")
        else:
            notes = (notes + f" · Mobile no.={mobile} (from register PDF)").strip(" ·")
        member["notes"] = notes
        n_roster += 1
        n_pos += pos.execute(
            "UPDATE customers SET mobile=?, notes=REPLACE(REPLACE(IFNULL(notes,''),'Phone missing in roster · ',''),'Phone missing in roster','') WHERE mobile=? AND name=?",
            (mobile, old, row["name"]),
        ).rowcount
    roster_data["members"] = members
    ROSTER.write_text(json.dumps(roster_data, ensure_ascii=False, indent=2), encoding="utf-8")
    pos.commit()
    print(f"applied roster={n_roster} pos={n_pos}")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--survey-only", action="store_true")
    p.add_argument("--ocr", action="store_true")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--spend-limit", type=float, default=2.0)
    p.add_argument("--limit", type=int, default=0, help="Max OCR calls (0=all has_ink)")
    args = p.parse_args()

    os.environ.setdefault("CONFIRM_PAID", "1")
    rows = targets()
    summary = survey(rows)
    if args.survey_only:
        return 0
    if args.ocr or args.apply:
        payload = ocr_phones(summary, spend_limit=args.spend_limit, limit=args.limit or None)
        if args.apply:
            apply(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
