"""Audit batch-1 (first 500): data quality + re-walk their pages for missed roster cards."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services import payment_batch  # noqa: E402

OUT = ROOT / "output" / "logs" / "batch1_audit.json"


def main() -> int:
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=500)
    p.add_argument("--rescan", action="store_true", help="Re-walk batch1 pages for missed roster members")
    p.add_argument("--spend-limit", type=float, default=2.0)
    args = p.parse_args()

    report = payment_batch.audit_batch1_data(limit=args.limit)
    lo, hi = report["page_span"]["min"], report["page_span"]["max"]
    print(
        f"BATCH1 count={report['batch1_count']} pages={lo}-{hi} "
        f"clean={report['clean']} issues={report['with_issues']}",
        flush=True,
    )
    print(
        f"Roster missing in 001-100 (never scanned): {report['roster_missing_low_001_100']}",
        flush=True,
    )
    if report["issues"][:20]:
        print("Sample issues:", flush=True)
        for it in report["issues"][:20]:
            print(" ", it, flush=True)

    gap = None
    if args.rescan:
        if os.getenv("CONFIRM_PAID") != "1":
            print("Set CONFIRM_PAID=1 to rescan pages", flush=True)
            return 2
        # Only pick up members not yet scanned at all (true misses)
        already = payment_batch.scanned_member_nos()
        before = len(already)
        print(f"RESCAN pages {lo}-{hi} for missed roster cards (already={before})", flush=True)
        gap = payment_batch.run_batch(
            target_new=200,  # cap gap-fill this pass
            start_page=lo,
            max_page=hi,
            dry_run=False,
            spend_limit_usd=args.spend_limit,
        )
        after = len(payment_batch.scanned_member_nos())
        gap["newly_found"] = after - before
        print(
            f"RESCAN done newly_found={gap['newly_found']} cost=${gap.get('cost_usd', 0):.4f} "
            f"unmatched={len(gap.get('unmatched_stamps') or [])}",
            flush=True,
        )
        # refresh audit after gap fill
        report = payment_batch.audit_batch1_data(limit=args.limit)

    payload = {"audit": report, "rescan": gap}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    # Stable list for the UI
    (ROOT / "output" / "logs" / "batch1_members.json").write_text(
        json.dumps({"count": len(report["member_nos"]), "member_nos": report["member_nos"]}, indent=2),
        encoding="utf-8",
    )
    print("WROTE", OUT, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
