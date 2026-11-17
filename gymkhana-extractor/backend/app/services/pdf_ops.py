from __future__ import annotations

import json
from pathlib import Path

import pymupdf

from ..config import settings


def inspect_pdf(pdf_path: Path | None = None) -> dict:
    path = pdf_path or settings.pdf_file
    doc = pymupdf.open(path)
    try:
        sample = []
        for i in [0, min(49, doc.page_count - 1), doc.page_count // 2, doc.page_count - 1]:
            page = doc[i]
            imgs = page.get_images(full=True)
            sample.append(
                {
                    "page": i + 1,
                    "width_pt": page.rect.width,
                    "height_pt": page.rect.height,
                    "rotation": page.rotation,
                    "images": len(imgs),
                }
            )
        return {
            "path": str(path),
            "size_bytes": path.stat().st_size,
            "page_count": doc.page_count,
            "metadata": doc.metadata,
            "sample": sample,
        }
    finally:
        doc.close()


def render_page(
    page_number: int,
    *,
    dpi: int | None = None,
    pdf_path: Path | None = None,
    out_dir: Path | None = None,
) -> Path:
    """Render one 1-based page to PNG. Never modifies the source PDF."""
    path = pdf_path or settings.pdf_file
    dpi = dpi or settings.render_dpi
    out_dir = out_dir or settings.original_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"page_{page_number:04d}.jpg"
    doc = pymupdf.open(path)
    try:
        if page_number < 1 or page_number > doc.page_count:
            raise ValueError(f"Page {page_number} out of range 1..{doc.page_count}")
        page = doc[page_number - 1]
        zoom = dpi / 72.0
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        pix.save(out, jpg_quality=85)
        meta = {
            "page": page_number,
            "dpi": dpi,
            "width": pix.width,
            "height": pix.height,
            "pdf_rotation": page.rotation,
        }
        out.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return out
    finally:
        doc.close()


def page_count(pdf_path: Path | None = None) -> int:
    path = pdf_path or settings.pdf_file
    doc = pymupdf.open(path)
    try:
        return doc.page_count
    finally:
        doc.close()
