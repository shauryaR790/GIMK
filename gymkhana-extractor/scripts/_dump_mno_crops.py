from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import cv2

from app.config import settings
from app.services import cv_layout, payment_extract

out = ROOT / "output" / "debug_mno"
out.mkdir(parents=True, exist_ok=True)

pages = [int(x) for x in (sys.argv[1:] or ["4", "17", "20"])]
for page in pages:
    path = settings.original_dir / f"page_{page:04d}.jpg"
    if not path.exists():
        path = settings.original_dir / f"page_{page:04d}.png"
    bgr = cv2.imread(str(path))
    warped = cv_layout._perspective_warp(bgr)
    oriented, angle = cv_layout.correct_orientation(warped)
    cards = cv_layout.split_cards(oriented)
    cv2.imwrite(str(out / f"page_{page:04d}_oriented.jpg"), oriented)
    print(f"page {page} angle={angle} cards={len(cards)}")
    for idx, (card_img, box) in enumerate(cards):
        upright = cv_layout.upright_card_for_grid(card_img)
        mno = cv_layout.detect_red_mno_box(upright)
        cv2.imwrite(str(out / f"page_{page:04d}_card{idx}_upright.jpg"), upright)
        if mno:
            vis = upright.copy()
            cv2.rectangle(vis, (mno.x, mno.y), (mno.x + mno.w, mno.y + mno.h), (0, 0, 255), 2)
            cv2.imwrite(str(out / f"page_{page:04d}_card{idx}_mno_box.jpg"), vis)
            crop = cv_layout.crop_box(upright, mno)
            cv2.imwrite(str(out / f"page_{page:04d}_card{idx}_mno_crop.jpg"), crop)
            big = payment_extract._upscale_mno(crop)
            cv2.imwrite(str(out / f"page_{page:04d}_card{idx}_mno_big.jpg"), big)
            print(f"  card{idx} mno={mno} crop={crop.shape}")
        else:
            print(f"  card{idx} NO red box")
print("wrote", out)
