"""Build image PDFs of register pages likely covering the 249 unscanned members.

Uses nearby scanned M.Nos' source_page to guess page ranges, then packs
rendered page images into ChatGPT-friendly chunk PDFs.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import cv2
from fpdf import FPDF

ROOT = Path(__file__).resolve().parents[1]
ROSTER = ROOT.parent / "server" / "roster" / "members-roster-2013.json"
DB = ROOT / "data" / "membership.db"
ORIG = ROOT / "output" / "pages" / "original"
OUT_DIR = ROOT / "output" / "exports" / "missing_page_imgs"

# ChatGPT-friendly: few pages, compressed JPEGs
PAGES_PER_PDF = 12
JPEG_MAX_EDGE = 1400
JPEG_QUALITY = 70


def pad(gr) -> str | None:
    digits = "".join(ch for ch in str(gr or "") if ch.isdigit())
    if not digits:
        return None
    return digits.zfill(3) if len(digits) <= 3 else digits


def as_int(no: str) -> int:
    return int("".join(ch for ch in no if ch.isdigit()) or 0)


def find_page_image(page: int) -> Path | None:
    for ext in (".jpg", ".jpeg", ".png"):
        p = ORIG / f"page_{page:04d}{ext}"
        if p.exists():
            return p
    return None


def page_to_jpeg_bytes(path: Path) -> bytes:
    img = cv2.imread(str(path))
    if img is None:
        raise ValueError(f"cannot read {path}")
    h, w = img.shape[:2]
    scale = min(1.0, JPEG_MAX_EDGE / max(h, w))
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY])
    if not ok:
        raise ValueError("jpeg encode failed")
    return buf.tobytes()


def main() -> int:
    data = json.loads(ROSTER.read_text(encoding="utf-8"))
    members = data["members"] if isinstance(data, dict) else data
    c = sqlite3.connect(DB)
    scanned_rows = c.execute(
        """
        SELECT m.member_no, m.source_page
        FROM members m
        WHERE m.member_no IN (SELECT member_no FROM payment_scans WHERE status='scanned')
          AND m.source_page IS NOT NULL
        """
    ).fetchall()
    scanned_map = {str(no): int(page) for no, page in scanned_rows if page}
    scanned_sorted = sorted((as_int(no), no, page) for no, page in scanned_map.items())

    missing = []
    for m in members:
        no = pad(m.get("gr"))
        if no and no not in scanned_map:
            missing.append(no)
    missing = sorted(set(missing), key=as_int)

    # Guess pages: for each missing id, take pages of nearest lower/higher scanned +/- 1
    candidate_pages: set[int] = set()
    missing_page_guess: dict[str, list[int]] = {}
    for mno in missing:
        n = as_int(mno)
        lo = None
        hi = None
        for sn, sno, sp in scanned_sorted:
            if sn < n:
                lo = (sn, sno, sp)
            elif sn > n and hi is None:
                hi = (sn, sno, sp)
                break
        pages = set()
        if lo:
            pages.update(range(max(1, lo[2] - 1), lo[2] + 2))
        if hi:
            pages.update(range(max(1, hi[2] - 1), hi[2] + 2))
        if lo and hi and hi[2] >= lo[2]:
            # include span between neighbors (capped)
            span = list(range(lo[2], hi[2] + 1))
            if len(span) <= 8:
                pages.update(span)
            else:
                pages.update(span[:3])
                pages.update(span[-3:])
        if not pages and scanned_sorted:
            # fallback: nothing nearby — skip wild guesses
            pass
        pages = {p for p in pages if find_page_image(p)}
        missing_page_guess[mno] = sorted(pages)
        candidate_pages.update(pages)

    pages = sorted(candidate_pages)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {
        "missing_count": len(missing),
        "candidate_pages": pages,
        "page_count": len(pages),
        "missing_page_guess": missing_page_guess,
        "pdfs": [],
    }

    tmp = OUT_DIR / "_tmp_jpg"
    tmp.mkdir(exist_ok=True)

    pdf_paths = []
    for chunk_i in range(0, len(pages), PAGES_PER_PDF):
        chunk = pages[chunk_i : chunk_i + PAGES_PER_PDF]
        pdf = FPDF(orientation="P", unit="mm", format="A4")
        pdf.set_auto_page_break(auto=False)
        for page in chunk:
            src = find_page_image(page)
            if not src:
                continue
            jpg_path = tmp / f"p{page:04d}.jpg"
            jpg_path.write_bytes(page_to_jpeg_bytes(src))
            pdf.add_page()
            # full-bleed image on A4
            pdf.image(str(jpg_path), x=5, y=5, w=200)
            pdf.set_xy(5, 290)
            pdf.set_font("Helvetica", "", 8)
            pdf.cell(0, 4, f"Register page {page}")
        out = OUT_DIR / f"missing_pages_part_{chunk_i // PAGES_PER_PDF + 1:02d}.pdf"
        pdf.output(str(out))
        pdf_paths.append(str(out))
        manifest["pdfs"].append({"file": out.name, "pages": chunk})
        print(f"WROTE {out} pages={chunk}", flush=True)

    # also write index text for ChatGPT context
    index_path = OUT_DIR / "README_which_pages.txt"
    lines = [
        f"Missing members: {len(missing)}",
        f"Candidate register pages packed: {len(pages)}",
        f"PDFs: {len(pdf_paths)} (max {PAGES_PER_PDF} pages each, image-based)",
        "",
        "Upload these PDFs to ChatGPT and ask it to read M.No + payment grid only.",
        "",
        "Missing M.No -> guessed pages:",
    ]
    for mno in missing:
        lines.append(f"  {mno}: {missing_page_guess.get(mno) or 'no guess'}")
    index_path.write_text("\n".join(lines), encoding="utf-8")
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print(f"DIR {OUT_DIR}")
    print(f"pdf_count={len(pdf_paths)} page_images={len(pages)} missing={len(missing)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
