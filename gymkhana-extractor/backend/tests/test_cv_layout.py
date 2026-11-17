from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.services import cv_layout  # noqa: E402


def _blank_card(h=800, w=600) -> np.ndarray:
    img = np.full((h, w, 3), 245, dtype=np.uint8)
    # draw a fake grid
    for i in range(13):
        y = 200 + i * 40
        cv2.line(img, (40, y), (w - 20, y), (0, 0, 0), 2)
    for i in range(6):
        x = 40 + i * 90
        cv2.line(img, (x, 200), (x, 200 + 12 * 40), (0, 0, 0), 2)
    # red mno box
    cv2.rectangle(img, (w - 120, 20), (w - 20, 80), (0, 0, 220), -1)
    return img


def test_ink_ratio_empty_vs_mark():
    img = np.full((100, 100, 3), 250, dtype=np.uint8)
    empty = cv_layout.ink_ratio(img, cv_layout.BBox(10, 10, 40, 40))
    cv2.putText(img, "600", (15, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
    marked = cv_layout.ink_ratio(img, cv_layout.BBox(10, 10, 80, 50))
    assert empty < 0.02
    assert marked > empty


def test_detect_grid_on_synthetic():
    card = _blank_card()
    grid, ys, xs, years, months = cv_layout.detect_grid(card)
    assert grid is not None
    assert len(months) >= 8
    assert len(years) >= 3


def test_split_landscape_two_cards():
    left = _blank_card(800, 500)
    right = _blank_card(800, 500)
    spread = np.hstack([left, right])
    cards = cv_layout.split_cards(spread)
    assert len(cards) == 2


@pytest.mark.skipif(
    not (ROOT / "output/pages/original/page_0001.png").exists(),
    reason="page render not present",
)
def test_analyze_real_page_one(tmp_path):
    layout = cv_layout.analyze_page(1, ROOT / "output/pages/original/page_0001.png", tmp_path)
    assert layout.page_number == 1
    assert len(layout.cards) >= 1
