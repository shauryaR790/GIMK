"""Correct members 002 and 003 from verified page-2 image content."""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.db import connect

NOW = datetime.now(timezone.utc).isoformat()

# Ground truth from page 2 photo (no amounts on either card)
TRUTH = [
    {
        "member_no": "002",
        "full_name": "Kiritkumar Maganlal Patel",
        "address": "G-160/3, Sector-19, Gandhinagar",
        "landline": "23260301",
        "mobile": "9687039172",
        "membership_start_month": 5,
        "membership_start_year": 2015,
        "due_month": 5,
        "next_due_year": None,
        "source_page": 2,
        "payments": [],  # empty grid 2024-2028
    },
    {
        "member_no": "003",
        "full_name": "C.R. Samajpati",
        "address": "Plot No. 127, Sector-8, Gandhinagar",
        "landline": "23230503",
        "mobile": None,
        "membership_start_month": 12,
        "membership_start_year": 2011,
        "due_month": 12,
        "next_due_year": None,
        "source_page": 2,
        "payments": [],
    },
]


def upsert(conn, row: dict) -> None:
    existing = conn.execute(
        "SELECT id FROM members WHERE member_no=? OR CAST(member_no AS INTEGER)=?",
        (row["member_no"], int(row["member_no"])),
    ).fetchone()
    phone = row["mobile"] or row["landline"]
    if existing:
        mid = int(existing["id"])
        conn.execute(
            """
            UPDATE members SET
              member_no=?, full_name=?, address=?, landline=?, mobile=?, phone=?,
              membership_start_month=?, membership_start_year=?, due_month=?, next_due_year=?,
              source_page=?, confidence=1, verified=1, updated_at=?
            WHERE id=?
            """,
            (
                row["member_no"],
                row["full_name"],
                row["address"],
                row["landline"],
                row["mobile"],
                phone,
                row["membership_start_month"],
                row["membership_start_year"],
                row["due_month"],
                row["next_due_year"],
                row["source_page"],
                NOW,
                mid,
            ),
        )
        conn.execute("DELETE FROM payments WHERE member_id=?", (mid,))
    else:
        cur = conn.execute(
            """
            INSERT INTO members (
              member_no, full_name, address, landline, mobile, phone,
              membership_start_month, membership_start_year, due_month, next_due_year,
              notes, source_page, confidence, verified, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, 1, 1, ?, ?)
            """,
            (
                row["member_no"],
                row["full_name"],
                row["address"],
                row["landline"],
                row["mobile"],
                phone,
                row["membership_start_month"],
                row["membership_start_year"],
                row["due_month"],
                row["next_due_year"],
                row["source_page"],
                NOW,
                NOW,
            ),
        )
        mid = int(cur.lastrowid)
    print("upserted", row["member_no"], "id", mid)


def main() -> None:
    conn = connect()
    for row in TRUTH:
        upsert(conn, row)
    conn.commit()
    for no in ("002", "003"):
        m = conn.execute("SELECT * FROM members WHERE member_no=?", (no,)).fetchone()
        print(dict(m))
        pays = conn.execute("SELECT * FROM payments WHERE member_id=?", (m["id"],)).fetchall()
        print(" payments", len(pays))
    conn.close()


if __name__ == "__main__":
    main()
