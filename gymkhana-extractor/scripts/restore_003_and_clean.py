"""Restore M.No 003 from page-2 extract; strip undated paid amounts; insert conflicted page-16 person if needed."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.db import connect

NOW = datetime.now(timezone.utc).isoformat()


def main() -> None:
    conn = connect()
    raw = conn.execute(
        "SELECT raw_json FROM extraction_results WHERE page_number=2 ORDER BY id DESC LIMIT 1"
    ).fetchone()
    data = json.loads(raw["raw_json"])
    samaj = next(m for m in data["members"] if str(m.get("member_no")).lstrip("0") == "3")

    # Restore 003
    row = conn.execute("SELECT id FROM members WHERE member_no='003'").fetchone()
    vals = (
        "003",
        samaj.get("full_name") or "C.R. Samajpati",
        samaj.get("address"),
        samaj.get("landline"),
        samaj.get("mobile"),
        samaj.get("mobile") or samaj.get("landline"),
        samaj.get("membership_start_month") or 12,
        samaj.get("membership_start_year") or 2011,
        samaj.get("due_month") or 12,
        None,
        2,
        1.0,
        1,
        NOW,
    )
    if row:
        mid = int(row["id"])
        conn.execute(
            """
            UPDATE members SET
              member_no=?, full_name=?, address=?, landline=?, mobile=?, phone=?,
              membership_start_month=?, membership_start_year=?, due_month=?, next_due_year=?,
              source_page=?, confidence=?, verified=?, updated_at=?
            WHERE id=?
            """,
            (*vals, mid),
        )
        conn.execute("DELETE FROM payments WHERE member_id=?", (mid,))
    else:
        conn.execute(
            """
            INSERT INTO members (
              member_no, full_name, address, landline, mobile, phone,
              membership_start_month, membership_start_year, due_month, next_due_year,
              notes, source_page, confidence, verified, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?)
            """,
            (*vals, NOW),
        )

    # Strip undated paid hallucinations
    cur = conn.execute(
        """
        UPDATE payments
        SET paid=0, amount=NULL
        WHERE paid=1 AND (payment_date IS NULL OR TRIM(payment_date)='')
        """
    )
    print("stripped_undated_paid", cur.rowcount)

    # Page 16 Chetan — keep as review note only (stamp was misread as 003)
    raw16 = conn.execute(
        "SELECT id, raw_json FROM extraction_results WHERE page_number=16 ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if raw16:
        d16 = json.loads(raw16["raw_json"])
        chetan = next((m for m in d16.get("members", []) if "Chetan" in str(m.get("full_name") or "")), None)
        if chetan:
            conn.execute(
                """
                INSERT INTO review_queue (page_number, result_id, reason, status, created_at, updated_at)
                VALUES (16, ?, ?, 'open', ?, ?)
                """,
                (
                    raw16["id"],
                    f"Possible misread M.No on p16: '{chetan.get('full_name')}' was tagged {chetan.get('member_no')}; 003 kept as Samajpati from p2",
                    NOW,
                    NOW,
                ),
            )

    # Mark 002 verified too
    conn.execute(
        "UPDATE members SET verified=1, full_name='Kiritkumar Maganlal Patel', updated_at=? WHERE member_no='002'",
        (NOW,),
    )
    conn.commit()

    for no in ("001", "002", "003"):
        print(no, dict(conn.execute("SELECT member_no, full_name, mobile, landline, source_page, verified FROM members WHERE member_no=?", (no,)).fetchone()))
    print(
        "undated_paid_left",
        conn.execute(
            "SELECT COUNT(*) n FROM payments WHERE paid=1 AND (payment_date IS NULL OR TRIM(payment_date)='')"
        ).fetchone()["n"],
    )
    conn.close()


if __name__ == "__main__":
    main()
