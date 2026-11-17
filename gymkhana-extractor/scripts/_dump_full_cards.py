import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import settings
from app.services import cv_layout

OUT = ROOT / "output" / "debug_phones" / "full"
OUT.mkdir(parents=True, exist_ok=True)

samples = [(11, 1, "022"), (16, 1, "039"), (24, 1, "050"), (4, 1, "006"), (114, 0, "227")]
for page, idx, gr in samples:
    path = settings.original_dir / f"page_{page:04d}.jpg"
    if not path.exists():
        path = settings.original_dir / f"page_{page:04d}.png"
    bgr = cv2.imread(str(path))
    warped = cv_layout._perspective_warp(bgr)
    oriented, _ = cv_layout.correct_orientation(warped)
    cards = cv_layout.split_cards(oriented)
    card, _ = cards[idx]
    upright = cv_layout.upright_card_for_grid(card)
    cv2.imwrite(str(OUT / f"p{page:04d}_c{idx}_gr{gr}_upright.jpg"), upright, [cv2.IMWRITE_JPEG_QUALITY, 90])
    print("wrote", OUT / f"p{page:04d}_c{idx}_gr{gr}_upright.jpg", upright.shape)
