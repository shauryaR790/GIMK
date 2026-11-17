"""CLI: create and run extraction/preprocess jobs locally."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.models import JobCreate  # noqa: E402
from app.services import pipeline  # noqa: E402
from app.services.cost import estimate_cost  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Gymkhana register extractor")
    parser.add_argument("--mode", choices=["preprocess", "extract", "full"], default="preprocess")
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int, default=10)
    parser.add_argument("--name", default="cli-job")
    parser.add_argument("--dry-run", action="store_true", help="Skip OpenAI calls")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--estimate-only", action="store_true")
    args = parser.parse_args()

    if args.estimate_only:
        print(json.dumps(estimate_cost(args.end - args.start + 1).model_dump(), indent=2))
        return 0

    job = pipeline.create_job(
        JobCreate(
            name=args.name,
            mode=args.mode,
            start_page=args.start,
            end_page=args.end,
            dry_run=args.dry_run,
            force=args.force,
        )
    )
    print("Created job:", json.dumps(job, indent=2))
    if args.mode in {"extract", "full"} and not args.dry_run:
        pages = args.end - args.start + 1
        est = estimate_cost(pages)
        print(
            f"\n*** PAID API WARNING ***\n"
            f"About to call OpenAI Vision for ~{pages} pages.\n"
            f"Estimated cost: ${est.est_usd} ({est.model}, detail={est.detail})\n"
            f"Re-run is blocked until you confirm in chat / pass --dry-run for a free pass.\n"
        )
        # Safety: require explicit env CONFIRM_PAID=1 for extract/full without dry-run
        import os

        if os.getenv("CONFIRM_PAID") != "1":
            print("Refusing paid run. Set CONFIRM_PAID=1 after approval, or use --dry-run / --mode preprocess.")
            return 2
        # Whole-page Vision is retired — use v2 cell pipeline instead.
        from app.config import settings as _settings

        if not _settings.allow_legacy_whole_page and os.getenv("ALLOW_LEGACY_WHOLE_PAGE") != "1":
            print(
                "REFUSED: legacy whole-page Vision extraction is disabled.\n"
                "Use: python scripts/run_v2_prototype.py --start 1 --end 10\n"
                "(CV layout locally first; cell transcription only with --transcribe CONFIRM_PAID=1)"
            )
            return 3

    result = pipeline.run_job(int(job["id"]), force=args.force, dry_run=args.dry_run)
    print("Finished:", json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
