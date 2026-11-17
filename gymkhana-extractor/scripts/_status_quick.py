import sqlite3

c = sqlite3.connect(r"data/membership.db")
scanned = c.execute(
    "select count(distinct member_no) from payment_scans where status='scanned'"
).fetchone()[0]
mx = c.execute("select max(page_number) from payment_scans").fetchone()[0]
print(f"scanned={scanned} maxpage={mx} remain_roster={1627 - scanned}")
