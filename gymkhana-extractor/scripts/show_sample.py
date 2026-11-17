"""Print a quick sample of extracted members (esp. page 1 / M.No 001)."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "membership.db"


def main() -> int:
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    print("members", conn.execute("SELECT COUNT(*) n FROM members").fetchone()["n"])
    print("payments", conn.execute("SELECT COUNT(*) n FROM payments").fetchone()["n"])
    print("unpaid", conn.execute("SELECT COUNT(*) n FROM payments WHERE paid=0").fetchone()["n"])
    print("--- members ---")
    for r in conn.execute(
        """
        SELECT member_no, full_name, mobile, landline, due_month, next_due_year,
               membership_start_month, membership_start_year, source_page
        FROM members ORDER BY CAST(member_no AS INTEGER), id
        """
    ):
        print(dict(r))
    print("--- member 001 payments ---")
    m = conn.execute(
        "SELECT id FROM members WHERE member_no IN ('001','1') ORDER BY id LIMIT 1"
    ).fetchone()
    if m:
        for p in conn.execute(
            "SELECT year, month, amount, paid, payment_date FROM payments WHERE member_id=? ORDER BY year",
            (m["id"],),
        ):
            print(dict(p))
    raw = conn.execute(
        "SELECT raw_json FROM extraction_results WHERE page_number=1 ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if raw:
        d = json.loads(raw["raw_json"])
        keys = [
            "member_no",
            "full_name",
            "address",
            "landline",
            "mobile",
            "membership_start_month",
            "membership_start_year",
            "due_month",
            "next_due_year",
            "year_entries",
        ]
        print("--- page 1 raw ---")
        print(json.dumps({k: d.get(k) for k in keys}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
