import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.db import connect

c = connect()
print("fields", c.execute("SELECT COUNT(*) n FROM field_extractions").fetchone()["n"])
print("blank", c.execute("SELECT COUNT(*) n FROM field_extractions WHERE is_blank=1").fetchone()["n"])
print("pending", c.execute("SELECT COUNT(*) n FROM field_extractions WHERE review_status='pending'").fetchone()["n"])
print("cells", c.execute("SELECT COUNT(*) n FROM field_extractions WHERE field_type='cell'").fetchone()["n"])
print(
    "by_page",
    [dict(r) for r in c.execute("SELECT page_number, COUNT(*) n FROM field_extractions GROUP BY page_number ORDER BY page_number")],
)
