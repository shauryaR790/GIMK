import sqlite3
from pathlib import Path

db = Path(__file__).resolve().parents[1] / "data" / "habsos.db"
c = sqlite3.connect(db)
print("seed", c.execute("select id from seed_marks where id like 'register%'").fetchall())
try:
    print("meta", c.execute("select count(*) from member_register_meta").fetchone()[0])
    print("pays", c.execute("select count(*) from member_register_payments").fetchone()[0])
    print(
        "sample",
        c.execute(
            """
            select m.member_no, m.scan_status, m.due_month, c.name
            from member_register_meta m
            join customers c on c.id = m.customer_id
            where m.member_no = '039'
            """
        ).fetchall(),
    )
    print(
        "years",
        c.execute(
            "select year, paid, amount, payment_date from member_register_payments where member_no='039' order by year"
        ).fetchall(),
    )
except Exception as err:
    print("ERR", err)
