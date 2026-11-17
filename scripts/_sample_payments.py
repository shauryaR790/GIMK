import json
import sqlite3
from pathlib import Path

db = Path(__file__).resolve().parents[1] / "gymkhana-extractor" / "data" / "membership.db"
c = sqlite3.connect(db)
c.row_factory = sqlite3.Row
print("payment_scans", c.execute("select count(*) from payment_scans where status='scanned'").fetchone()[0])
print("members", c.execute("select count(*) from members").fetchone()[0])
print("payments paid", c.execute("select count(*) from payments where paid=1").fetchone()[0])
row = c.execute("select * from payment_scans where member_no='001'").fetchone()
print(dict(row))
print(json.loads(row["raw_json"]))
# join style export sample
rows = c.execute(
    """
    SELECT m.member_no, m.full_name, m.due_month, m.membership_start_year, m.next_due_year, m.source_page,
           p.year, p.month, p.amount, p.paid, p.payment_date, p.notes
    FROM members m
    LEFT JOIN payments p ON p.member_id = m.id
    WHERE m.member_no IN ('001','002','010')
    ORDER BY CAST(m.member_no AS INTEGER), p.year
    """
).fetchall()
for r in rows:
    print(dict(r))
