import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import settings
from app.services import cv_layout
from app.services import payment_extract

OUT = ROOT / "output" / "debug_phones" / "full"
OUT.mkdir(parents=True, exist_ok=True)


def dump_page(page: int):
    path = settings.original_dir / f"page_{page:04d}.jpg"
    if not path.exists():
        path = settings.original_dir / f"page_{page:04d}.png"
    bgr = cv2.imread(str(path))
    warped = cv_layout._perspective_warp(bgr)
    oriented, angle = cv_layout.correct_orientation(warped)
    cards = cv_layout.split_cards(oriented)
    print("page", page, "angle", angle, "cards", len(cards))
    for idx, (card, _) in enumerate(cards):
        upright = cv_layout.upright_card_for_grid(card)
        mno_img = cv_layout.header_mno_band(upright)
        # sticky-ish: top-right quadrant of header
        h, w = upright.shape[:2]
        sticky = upright[0 : int(h * 0.28), int(w * 0.45) : w].copy()
        base = OUT / f"p{page:04d}_c{idx}"
        cv2.imwrite(str(base.with_name(base.name + "_upright.jpg")), upright, [cv2.IMWRITE_JPEG_QUALITY, 88])
        cv2.imwrite(str(base.with_name(base.name + "_mno.jpg")), mno_img, [cv2.IMWRITE_JPEG_QUALITY, 90])
        cv2.imwrite(str(base.with_name(base.name + "_sticky.jpg")), sticky, [cv2.IMWRITE_JPEG_QUALITY, 90])
        # quick vision mno
        try:
            res = payment_extract.read_member_no(mno_img)
            print(" ", idx, "mno", res.member_no, "name", res.member_name)
        except Exception as err:
            print(" ", idx, "mno failed", err)


if __name__ == "__main__":
    for page in [16, 11, 24, 114]:
        dump_page(page)
