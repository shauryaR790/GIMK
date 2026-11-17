"""List preprocessed pages that look like dual-card spreads."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
pre = ROOT / "output/pages/preprocessed"
rows = []
for meta in sorted(pre.glob("page_*.meta.json")):
    data = json.loads(meta.read_text(encoding="utf-8"))
    w, h = data.get("width") or 0, data.get("height") or 0
    page = int(meta.name.split("_")[1].split(".")[0])
    if w and h and (w >= h * 1.15 or h >= w * 1.35):
        rows.append((page, w, h, data.get("rotation_applied")))
print("spread_pages", len(rows))
print("pages", [p for p, *_ in rows[:80]], "..." if len(rows) > 80 else "")
print("all", [p for p, *_ in rows])
