import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.db import connect

conn = connect()
rows = conn.execute(
    """
    SELECT m.member_no, m.full_name, p.year, p.amount, p.paid, p.payment_date, p.month, p.source_page
    FROM payments p
    JOIN members m ON m.id = p.member_id
    WHERE p.amount = 600
    ORDER BY CAST(m.member_no AS INTEGER), p.year
    """
).fetchall()
print("600_rows", len(rows))
for r in rows:
    print(dict(r))
# members 002 003 payments
for no in ("002", "003", "004"):
    m = conn.execute("SELECT id, full_name FROM members WHERE member_no=?", (no,)).fetchone()
    print(no, dict(m) if m else None)
    if m:
        for p in conn.execute(
            "SELECT year, amount, paid, payment_date FROM payments WHERE member_id=?",
            (m["id"],),
        ):
            print(" ", dict(p))
conn.close()
