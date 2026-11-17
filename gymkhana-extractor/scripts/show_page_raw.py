import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.db import connect

pages = [int(x) for x in sys.argv[1:]] or [1, 2, 3]
conn = connect()
for page in pages:
    print(f"===== PAGE {page} =====")
    raw = conn.execute(
        "SELECT id, raw_json FROM extraction_results WHERE page_number=? ORDER BY id DESC LIMIT 1",
        (page,),
    ).fetchone()
    if not raw:
        print("no extraction")
        continue
    d = json.loads(raw["raw_json"])
    print(json.dumps(d, indent=2, ensure_ascii=False)[:2500])
    m = conn.execute(
        "SELECT * FROM members WHERE source_page=? OR member_no IN (?, ?)",
        (page, d.get("member_no"), f"{int(d['member_no']):03d}" if str(d.get("member_no") or "").isdigit() else None),
    ).fetchall()
    for row in m:
        print("member", dict(row))
conn.close()
