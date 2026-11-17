"""Inspect PDF metadata without loading all page images into memory."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import fitz

PDF = Path(__file__).resolve().parents[1] / "input" / "THE PDF.pdf"


def main() -> int:
    if not PDF.exists():
        print(f"MISSING: {PDF}", file=sys.stderr)
        return 1
    doc = fitz.open(PDF)
    sample_idx = sorted(
        {
            0,
            1,
            2,
            3,
            4,
            min(49, doc.page_count - 1),
            doc.page_count // 2,
            doc.page_count - 1,
        }
    )
    pages = []
    for i in sample_idx:
        page = doc[i]
        rect = page.rect
        images = page.get_images(full=True)
        first = None
        if images:
            xref = images[0][0]
            try:
                info = doc.extract_image(xref)
                first = {
                    "width": info.get("width"),
                    "height": info.get("height"),
                    "ext": info.get("ext"),
                    "colorspace": info.get("colorspace"),
                    "bytes": len(info.get("image", b"")),
                }
            except Exception as exc:  # noqa: BLE001
                first = {"error": str(exc)}
        pages.append(
            {
                "page": i + 1,
                "width_pt": round(rect.width, 2),
                "height_pt": round(rect.height, 2),
                "rotation": page.rotation,
                "image_count": len(images),
                "first_image": first,
            }
        )
    out = {
        "path": str(PDF),
        "size_bytes": PDF.stat().st_size,
        "size_gb": round(PDF.stat().st_size / (1024**3), 3),
        "page_count": doc.page_count,
        "metadata": doc.metadata,
        "is_pdf": doc.is_pdf,
        "needs_pass": doc.needs_pass,
        "sample_pages": pages,
    }
    doc.close()
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
