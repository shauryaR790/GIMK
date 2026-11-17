from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.services import pdf_ops, preprocess  # noqa: E402
from app.services.cost import estimate_cost  # noqa: E402


def test_cost_estimate_positive():
    est = estimate_cost(10)
    assert est.pages == 10
    assert est.est_usd > 0


def test_render_and_preprocess_page_one(tmp_path):
    orig_dir = tmp_path / "orig"
    pre_dir = tmp_path / "pre"
    orig_dir.mkdir()
    pre_dir.mkdir()
    out = pdf_ops.render_page(1, dpi=72, out_dir=orig_dir)
    assert out.exists()
    pre, meta = preprocess.preprocess_image(out, pre_dir / out.name)
    assert pre.exists()
    assert "rotation_applied" in meta
