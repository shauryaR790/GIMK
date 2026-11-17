import sqlite3
from pathlib import Path

db = Path(__file__).resolve().parents[1] / "data" / "habsos.db"
c = sqlite3.connect(db)
print("db", db, "exists", db.exists())
print("customers", c.execute("select count(*) from customers").fetchone()[0])
print(
    "roster",
    c.execute("select count(*) from customers where govt_id_label like 'Roster%'").fetchone()[0],
)
print("seed", c.execute("select id from seed_marks where id like 'roster%'").fetchall())
rows = c.execute(
    """
    select member_code, name, mobile, govt_id_label, membership_status
    from customers
    where govt_id_label like 'Roster%'
    order by cast(replace(govt_id_label, 'Roster Gr.', '') as integer)
    limit 5
    """
).fetchall()
print("sample", rows)
print(
    "A.B.Chudasma?",
    c.execute(
        "select member_code, name, mobile, govt_id_label from customers where name like '%Chudasma%'"
    ).fetchall(),
)
