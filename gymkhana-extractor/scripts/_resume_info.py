import sqlite3

c = sqlite3.connect(r"data/membership.db")
scanned = c.execute(
    "select count(distinct member_no) from payment_scans where status='scanned'"
).fetchone()[0]
maxpage = c.execute("select max(page_number) from payment_scans").fetchone()[0] or 1
print(f"scanned={scanned}")
print(f"maxpage={maxpage}")
print(f"remain_for_500={max(0, 500 - scanned)}")
