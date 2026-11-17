"""Quick accuracy probe: read M.No (+ optional grid) on a few pages."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import cv2

from app.config import settings
from app.services import cv_layout, payment_batch, payment_extract

os.environ.setdefault("CONFIRM_PAID", "1")


def main() -> int:
    pages = [int(x) for x in (sys.argv[1:] or ["4", "5", "17", "18", "20"])]
    roster = payment_batch.load_roster_nos()
    payment_batch.seed_roster()
    for page in pages:
        path = settings.original_dir / f"page_{page:04d}.jpg"
        if not path.exists():
            path = settings.original_dir / f"page_{page:04d}.png"
        bgr = cv2.imread(str(path))
        warped = cv_layout._perspective_warp(bgr)
        oriented, _ = cv_layout.correct_orientation(warped)
        cards = cv_layout.split_cards(oriented)
        print(f"=== page {page} cards={len(cards)} ===", flush=True)
        for idx, (card_img, _) in enumerate(cards):
            result, meta = payment_extract.extract_payments_from_card(
                card_img, roster_nos=roster
            )
            paid = [p.model_dump() for p in result.payments if p.paid]
            print(
                json.dumps(
                    {
                        "card": idx,
                        "member_no": result.member_no,
                        "in_roster": result.member_no in roster if result.member_no else False,
                        "raw_mno": meta.get("raw_mno"),
                        "due_month": result.due_month,
                        "start_year_note": result.start_year_note,
                        "paid": paid,
                        "cost": meta.get("cost_usd"),
                        "off_roster": meta.get("off_roster"),
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
