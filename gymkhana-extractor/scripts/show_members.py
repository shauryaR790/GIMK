import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.db import connect

want = sys.argv[1:] or ["002", "003"]
conn = connect()
raw = conn.execute(
    "SELECT raw_json FROM extraction_results WHERE page_number=2 ORDER BY id DESC LIMIT 1"
).fetchone()
if raw:
    print("RAW PAGE 2")
    print(json.dumps(json.loads(raw["raw_json"]), indent=2, ensure_ascii=False)[:4000])
for no in want:
    bare = "".join(ch for ch in no if ch.isdigit())
    rows = conn.execute(
        """
        SELECT * FROM members
        WHERE member_no = ? OR CAST(member_no AS INTEGER) = ?
        """,
        (no, int(bare)),
    ).fetchall()
    for m in rows:
        print("MEMBER", dict(m))
        pays = conn.execute(
            "SELECT year, month, amount, paid, payment_date FROM payments WHERE member_id=? ORDER BY year",
            (m["id"],),
        ).fetchall()
        for p in pays:
            print("  pay", dict(p))
conn.close()
