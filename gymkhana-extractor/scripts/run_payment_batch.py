"""Payment-only batches against Active Users roster (1627)."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services import payment_batch  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--seed-only", action="store_true")
    p.add_argument("--target", type=int, default=500, help="New members to payment-scan this batch")
    p.add_argument("--start-page", type=int, default=1)
    p.add_argument("--max-page", type=int, default=757)
    p.add_argument("--spend-limit", type=float, default=3.0)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--wipe", action="store_true", help="Clear polluted payment scans before run")
    args = p.parse_args()

    if args.wipe:
        wiped = payment_batch.wipe_bad_payment_run()
        print("WIPE", json.dumps(wiped, indent=2), flush=True)

    seed = payment_batch.seed_roster()
    print("SEED", json.dumps(seed, indent=2), flush=True)
    if args.seed_only:
        return 0

    if not args.dry_run and os.getenv("CONFIRM_PAID") != "1":
        print("Set CONFIRM_PAID=1 for payment Vision calls (M.No+grid crops only).")
        return 2

    result = payment_batch.run_batch(
        target_new=args.target,
        start_page=args.start_page,
        max_page=args.max_page,
        dry_run=args.dry_run,
        spend_limit_usd=args.spend_limit,
    )
    # Compact print
    slim = {k: v for k, v in result.items() if k != "pages_done"}
    slim["pages_done_count"] = len(result.get("pages_done") or [])
    slim["first_50_scanned"] = (result.get("scanned_this_batch") or [])[:50]
    print(json.dumps(slim, indent=2))
    Path(ROOT / "output" / "logs" / "payment_batch_last.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
