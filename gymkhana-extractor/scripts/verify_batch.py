"""Verify first batch: sequence, amounts, sample members."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.db import connect

conn = connect()
members = conn.execute(
    """
    SELECT member_no, full_name, mobile, landline, membership_start_year, due_month, source_page
    FROM members
    ORDER BY CAST(member_no AS INTEGER), member_no
    """
).fetchall()
print("members", len(members))
print("first25:")
for r in members[:25]:
    print(
        f"  {r['member_no']:>5} | {r['full_name']!s:<40} | mob={r['mobile'] or '—':<12} | "
        f"start={r['membership_start_year']} due_m={r['due_month']} p{r['source_page']}"
    )

nums = []
for r in members:
    d = "".join(ch for ch in str(r["member_no"] or "") if ch.isdigit())
    if d:
        nums.append(int(d))
present = set(nums)
if nums:
    lo, hi = min(nums), max(nums)
    missing = [i for i in range(lo, hi + 1) if i not in present]
    print(f"span {lo}-{hi} missing_count={len(missing)}")
    print("missing_first50", missing[:50])

paid = conn.execute(
    "SELECT COUNT(*) n FROM payments WHERE paid=1 AND amount IS NOT NULL"
).fetchone()["n"]
paid_no_amt = conn.execute(
    "SELECT COUNT(*) n FROM payments WHERE paid=1 AND (amount IS NULL OR amount<=0)"
).fetchone()["n"]
amt600 = conn.execute(
    "SELECT COUNT(*) n FROM payments WHERE amount=600"
).fetchone()["n"]
empty_grids = conn.execute(
    """
    SELECT COUNT(*) n FROM members m
    WHERE NOT EXISTS (SELECT 1 FROM payments p WHERE p.member_id=m.id)
    """
).fetchone()["n"]
print("paid_with_amount", paid, "paid_without_amount", paid_no_amt, "amount_600_rows", amt600)
print("members_with_no_payment_rows", empty_grids)

# 002 / 003 check
for no in ("001", "002", "003", "004", "005"):
    row = conn.execute(
        "SELECT member_no, full_name, mobile, landline FROM members WHERE member_no=? OR CAST(member_no AS INTEGER)=?",
        (no, int(no)),
    ).fetchone()
    print("check", no, dict(row) if row else "MISSING")
    if row:
        pays = conn.execute(
            "SELECT year, amount, paid, payment_date FROM payments WHERE member_id=? ORDER BY year",
            (row["id"] if "id" in row.keys() else conn.execute("SELECT id FROM members WHERE member_no=?", (row["member_no"],)).fetchone()["id"],),
        ).fetchall()
        # fix: get id properly
conn.close()

conn = connect()
for no in ("001", "002", "003"):
    row = conn.execute("SELECT * FROM members WHERE member_no=?", (no,)).fetchone()
    if not row:
        row = conn.execute(
            "SELECT * FROM members WHERE CAST(member_no AS INTEGER)=?", (int(no),)
        ).fetchone()
    if not row:
        print(no, "MISSING")
        continue
    pays = [
        dict(p)
        for p in conn.execute(
            "SELECT year, amount, paid, payment_date FROM payments WHERE member_id=? ORDER BY year",
            (row["id"],),
        )
    ]
    print(no, row["full_name"], "pays", pays)
conn.close()
