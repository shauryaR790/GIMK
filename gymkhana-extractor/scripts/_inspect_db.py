import sqlite3
from pathlib import Path

db = Path(__file__).resolve().parents[1] / "data" / "membership.db"
c = sqlite3.connect(db)
tables = c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
print("tables", tables)
for (t,) in tables:
    print("==", t)
    print(c.execute(f"PRAGMA table_info({t})").fetchall())
    print("count", c.execute(f"select count(*) from {t}").fetchone()[0])
    cols = [r[1] for r in c.execute(f"PRAGMA table_info({t})").fetchall()]
    row = c.execute(f"select * from {t} limit 1").fetchone()
    if row:
        print(dict(zip(cols, row)))
