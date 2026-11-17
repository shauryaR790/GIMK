import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db import connect  # noqa: E402
from app.services.cost import estimate_cost  # noqa: E402


def main() -> None:
    conn = connect()
    print("preprocessed", conn.execute("SELECT COUNT(*) n FROM source_pages WHERE preprocess_status='done'").fetchone()["n"])
    print("extracted", conn.execute("SELECT COUNT(*) n FROM source_pages WHERE extract_status='done'").fetchone()["n"])
    print("members", conn.execute("SELECT COUNT(*) n FROM members").fetchone()["n"])
    print("payments", conn.execute("SELECT COUNT(*) n FROM payments").fetchone()["n"])
    jobs = conn.execute("SELECT id, name, mode, status, start_page, end_page, completed_pages, failed_pages, actual_cost_usd, current_page FROM extraction_jobs ORDER BY id DESC LIMIT 3").fetchall()
    for j in jobs:
        print("job", dict(j))
    conn.close()
    print("estimate_full", estimate_cost(757).model_dump())


if __name__ == "__main__":
    main()
