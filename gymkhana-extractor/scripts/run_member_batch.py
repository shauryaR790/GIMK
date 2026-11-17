"""Extract pages in order until we have N members (default 100). Uses dual-card split Vision."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db import connect, init_db  # noqa: E402
from app.models import JobCreate  # noqa: E402
from app.services import pipeline  # noqa: E402
from app.services.cost import estimate_cost  # noqa: E402


def wipe_pages(start: int, end: int) -> None:
    """Hard wipe members/payments/results for a page range (including verified)."""
    init_db()
    pages = list(range(start, end + 1))
    ph = ",".join("?" * len(pages))
    with connect() as conn:
        mids = [
            int(r["id"])
            for r in conn.execute(
                f"SELECT id FROM members WHERE source_page IN ({ph})",
                pages,
            ).fetchall()
        ]
        if mids:
            mph = ",".join("?" * len(mids))
            conn.execute(f"DELETE FROM payments WHERE member_id IN ({mph})", mids)
            conn.execute(f"DELETE FROM members WHERE id IN ({mph})", mids)
        conn.execute(f"DELETE FROM payments WHERE source_page IN ({ph})", pages)
        rids = [
            int(r["id"])
            for r in conn.execute(
                f"SELECT id FROM extraction_results WHERE page_number IN ({ph})",
                pages,
            ).fetchall()
        ]
        if rids:
            rph = ",".join("?" * len(rids))
            conn.execute(f"DELETE FROM review_queue WHERE result_id IN ({rph})", rids)
        conn.execute(f"DELETE FROM review_queue WHERE page_number IN ({ph})", pages)
        conn.execute(f"DELETE FROM extraction_results WHERE page_number IN ({ph})", pages)
        # Also drop members not tied to these pages but left from bad prior runs in this band
        conn.execute(
            f"""
            UPDATE source_pages
            SET extract_status='pending', error=NULL, updated_at=datetime('now')
            WHERE page_number IN ({ph})
            """,
            pages,
        )
        conn.commit()
    print(f"Wiped extract data for pages {start}-{end}")


def wipe_all_members() -> None:
    init_db()
    with connect() as conn:
        conn.execute("DELETE FROM payments")
        conn.execute("DELETE FROM members")
        conn.execute("DELETE FROM review_queue")
        conn.execute("DELETE FROM extraction_results")
        conn.execute(
            "UPDATE source_pages SET extract_status='pending', error=NULL, updated_at=datetime('now')"
        )
        conn.commit()
    print("Wiped ALL members/payments/results")


def member_count() -> int:
    with connect() as conn:
        return int(conn.execute("SELECT COUNT(*) n FROM members").fetchone()["n"])


def paid_without_amount() -> int:
    with connect() as conn:
        return int(
            conn.execute(
                "SELECT COUNT(*) n FROM payments WHERE paid=1 AND (amount IS NULL OR amount=0)"
            ).fetchone()["n"]
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target-members", type=int, default=100)
    parser.add_argument("--start-page", type=int, default=1)
    parser.add_argument("--max-page", type=int, default=120)
    parser.add_argument("--wipe-all", action="store_true", help="Clear entire DB before batch")
    parser.add_argument("--no-wipe", action="store_true", help="Resume without deleting existing rows")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.wipe_all:
        wipe_all_members()
    elif not args.no_wipe:
        wipe_pages(args.start_page, args.max_page)

    pages_needed = args.max_page - args.start_page + 1
    if not args.dry_run:
        if os.getenv("CONFIRM_PAID") != "1":
            est = estimate_cost(pages_needed)
            print(f"Refusing paid run. Est up to ${est.est_usd} for {pages_needed} pages. Set CONFIRM_PAID=1")
            return 2

    job = pipeline.create_job(
        JobCreate(
            name=f"batch-{args.target_members}-from-p{args.start_page}",
            mode="extract",
            start_page=args.start_page,
            end_page=args.max_page,
            dry_run=args.dry_run,
            force=True,
        )
    )
    job_id = int(job["id"])
    print("Created job", job_id, "target members", args.target_members)

    # Run page-by-page so we can stop near target
    pipeline.setup_logging()
    with connect() as conn:
        conn.execute(
            "UPDATE extraction_jobs SET status='running', paused=0, updated_at=datetime('now') WHERE id=?",
            (job_id,),
        )
        conn.commit()

    for page in range(args.start_page, args.max_page + 1):
        before = member_count()
        if before >= args.target_members:
            print(f"Reached {before} members before page {page}; stopping.")
            break
        try:
            pipeline.process_page(job_id, page, mode="extract", dry_run=args.dry_run, force=True)
            with connect() as conn:
                conn.execute(
                    "UPDATE extraction_jobs SET completed_pages=completed_pages+1, current_page=?, updated_at=datetime('now') WHERE id=?",
                    (page, job_id),
                )
                # accumulate cost from last result
                row = conn.execute(
                    "SELECT cost_usd FROM extraction_results WHERE page_number=? ORDER BY id DESC LIMIT 1",
                    (page,),
                ).fetchone()
                if row and row["cost_usd"]:
                    conn.execute(
                        "UPDATE extraction_jobs SET actual_cost_usd=COALESCE(actual_cost_usd,0)+? WHERE id=?",
                        (row["cost_usd"], job_id),
                    )
                conn.commit()
        except Exception as exc:  # noqa: BLE001
            print(f"PAGE {page} FAILED: {exc}")
            with connect() as conn:
                conn.execute(
                    "UPDATE extraction_jobs SET failed_pages=failed_pages+1, updated_at=datetime('now') WHERE id=?",
                    (job_id,),
                )
                conn.commit()
            continue

        after = member_count()
        print(
            f"page {page}: members {before}->{after} (+{after-before}) | "
            f"bad_paid={paid_without_amount()}"
        )
        if after >= args.target_members:
            print(f"Target reached: {after} members after page {page}")
            break

    with connect() as conn:
        conn.execute(
            "UPDATE extraction_jobs SET status='completed', updated_at=datetime('now') WHERE id=?",
            (job_id,),
        )
        conn.commit()

    # Sequence report
    with connect() as conn:
        rows = conn.execute(
            "SELECT member_no, full_name, mobile, landline FROM members ORDER BY CAST(member_no AS INTEGER), member_no"
        ).fetchall()
        pays = conn.execute(
            "SELECT COUNT(*) n FROM payments WHERE paid=1 AND amount IS NOT NULL"
        ).fetchone()["n"]
        fake = paid_without_amount()
        invent = conn.execute(
            "SELECT COUNT(*) n FROM payments WHERE paid=1 AND amount=600 AND payment_date IS NULL"
        ).fetchone()["n"]

    nums = []
    for r in rows:
        d = "".join(ch for ch in str(r["member_no"] or "") if ch.isdigit())
        if d:
            nums.append(int(d))
    print("--- DONE ---")
    print("members", len(rows))
    print("first20", [r["member_no"] for r in rows[:20]])
    if nums:
        missing = [i for i in range(min(nums), min(max(nums), min(nums) + 120) + 1) if i not in set(nums)]
        print("missing_in_span_sample", missing[:40], "count", len(missing))
    print("paid_with_amount", pays, "paid_without_amount", fake, "paid600_no_date", invent)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
