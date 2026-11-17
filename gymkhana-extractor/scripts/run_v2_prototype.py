"""v2 10-page prototype: OpenCV layout + optional cell transcription."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services import v2_pipeline  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--start", type=int, default=1)
    p.add_argument("--end", type=int, default=10)
    p.add_argument("--transcribe", action="store_true", help="Call Vision on non-empty crops only")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--estimate-only", action="store_true")
    p.add_argument("--spend-limit", type=float, default=None)
    args = p.parse_args()

    print(json.dumps(v2_pipeline.estimate_v2(args.end - args.start + 1), indent=2))
    if args.estimate_only:
        return 0

    if args.transcribe and not args.dry_run and os.getenv("CONFIRM_PAID") != "1":
        print("Refusing paid cell transcription. Set CONFIRM_PAID=1 or use --dry-run / omit --transcribe")
        return 2

    result = v2_pipeline.run_prototype(
        start_page=args.start,
        end_page=args.end,
        transcribe=args.transcribe,
        dry_run=args.dry_run,
        spend_limit_usd=args.spend_limit,
    )
    print(json.dumps({k: v for k, v in result.items() if k != "pages"}, indent=2))
    print("pages:", json.dumps(result["pages"], indent=2)[:2000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
