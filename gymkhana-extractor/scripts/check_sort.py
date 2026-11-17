import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.db import connect

conn = connect()
rows = conn.execute(
    "SELECT member_no, full_name FROM members ORDER BY CAST(member_no AS INTEGER), member_no, id"
).fetchall()
print("count", len(rows))
print("first10", [r["member_no"] for r in rows[:10]])
print("last10", [r["member_no"] for r in rows[-10:]])
# any non-numeric?
bad = [r["member_no"] for r in rows if r["member_no"] and not str(r["member_no"]).isdigit()]
print("non_digit", bad[:20], "n=", len(bad))
nulls = sum(1 for r in rows if not r["member_no"])
print("null_member_no", nulls)
conn.close()
