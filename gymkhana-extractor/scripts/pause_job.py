import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.db import connect

job_id = int(sys.argv[1]) if len(sys.argv) > 1 else 4
conn = connect()
conn.execute(
    "UPDATE extraction_jobs SET status='paused', paused=1, updated_at=? WHERE id=?",
    (datetime.now(timezone.utc).isoformat(), job_id),
)
conn.commit()
print(dict(conn.execute("SELECT id, status, paused, completed_pages, current_page, actual_cost_usd FROM extraction_jobs WHERE id=?", (job_id,)).fetchone()))
conn.close()
