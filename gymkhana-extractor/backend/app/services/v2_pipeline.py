"""v2 prototype: OpenCV layout + cell crops + optional cell transcription + human review."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import cv2

from ..config import settings
from ..db import connect, db_session, init_db
from . import cell_transcribe, cv_layout, pdf_ops
from .cost import estimate_cost


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure() -> None:
    settings.crop_dir.mkdir(parents=True, exist_ok=True)
    settings.layout_dir.mkdir(parents=True, exist_ok=True)
    init_db()


def estimate_v2(pages: int = 10) -> dict:
    """Estimate after local CV: counts crops that would need API (non-empty ink)."""
    ensure()
    # Rough upper bound: header fields (3) + up to 12*5 cells per card, 2 cards/page
    # Actual estimate after dry layout preferred — here provide conservative max + cell token rates
    max_crops_per_page = 2 * (3 + 12 * 5)
    # Most cells empty; assume ~8% non-empty need API (empirical starting guess)
    est_api_crops = int(pages * max_crops_per_page * 0.08)
    per = estimate_cost(1)
    # Smaller crops ≈ fewer image tokens; use ~0.35x whole-page estimate per crop
    est_usd = round(est_api_crops * per.est_usd * 0.35, 4)
    return {
        "pages": pages,
        "max_crops_if_all_filled": pages * max_crops_per_page,
        "est_nonempty_crops": est_api_crops,
        "est_usd": est_usd,
        "spend_limit_usd": settings.api_spend_limit_usd,
        "notes": (
            "CV runs locally first. Empty cells skip API. "
            "Cache prevents repeat charges. Call /api/v2/layout-preview for exact crop counts."
        ),
    }


def layout_page(page_number: int, *, force_render: bool = False) -> dict:
    ensure()
    original = settings.original_dir / f"page_{page_number:04d}.png"
    if force_render or not original.exists():
        jpg = settings.original_dir / f"page_{page_number:04d}.jpg"
        if jpg.exists() and not force_render:
            original = jpg
        else:
            original = pdf_ops.render_page(page_number, out_dir=settings.original_dir)
    layout = cv_layout.analyze_page(page_number, original, settings.layout_dir)
    # Persist crop files for fields + cells
    crops_meta = []
    for card in layout.cards:
        card_img = cv2.imread(layout.debug_paths[f"card{card.card_index}"])
        if card_img is None:
            continue
        field_specs = [
            ("member_no", card.member_no_box, None, None),
            ("name", card.name_box, None, None),
            ("phone", card.phone_box, None, None),
        ]
        for field_type, box, month, year in field_specs:
            if not box:
                continue
            crop = cv_layout.crop_box(card_img, box)
            rel = f"page_{page_number:04d}_c{card.card_index}_{field_type}.jpg"
            path = settings.crop_dir / rel
            cv2.imwrite(str(path), crop, [cv2.IMWRITE_JPEG_QUALITY, 92])
            ink = cv_layout.ink_ratio(card_img, box)
            crops_meta.append(
                {
                    "page_number": page_number,
                    "card_index": card.card_index,
                    "field_type": field_type,
                    "month": month,
                    "year": year,
                    "crop_path": str(path),
                    "ink_ratio": ink,
                }
            )
        for cell in card.cells:
            box = cell["bbox"]
            crop = cv_layout.crop_box(card_img, box)
            rel = f"page_{page_number:04d}_c{card.card_index}_y{cell['year']}_m{cell['month']:02d}.jpg"
            path = settings.crop_dir / rel
            cv2.imwrite(str(path), crop, [cv2.IMWRITE_JPEG_QUALITY, 92])
            ink = cv_layout.ink_ratio(card_img, cv_layout.BBox(**box))
            crops_meta.append(
                {
                    "page_number": page_number,
                    "card_index": card.card_index,
                    "field_type": "cell",
                    "month": cell["month"],
                    "year": cell["year"],
                    "crop_path": str(path),
                    "ink_ratio": ink,
                }
            )

    nonempty = [c for c in crops_meta if c["ink_ratio"] >= settings.ink_ratio_empty]
    return {
        "page_number": page_number,
        "rotation_applied": layout.rotation_applied,
        "cards": len(layout.cards),
        "crops_total": len(crops_meta),
        "crops_nonempty": len(nonempty),
        "crops_empty_skipped": len(crops_meta) - len(nonempty),
        "debug_paths": layout.debug_paths,
        "crops": crops_meta,
    }


def upsert_field_row(conn, row: dict) -> int:
    cur = conn.execute(
        """
        INSERT INTO field_extractions (
          page_number, card_index, field_type, month, year, crop_path, image_sha256,
          ink_ratio, exact_visible_text, transcribed_value, corrected_value,
          uncertain_characters, confidence, is_blank, is_unreadable,
          review_status, cost_usd, cached, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)
        ON CONFLICT(page_number, card_index, field_type, month, year) DO UPDATE SET
          crop_path=excluded.crop_path,
          image_sha256=excluded.image_sha256,
          ink_ratio=excluded.ink_ratio,
          exact_visible_text=excluded.exact_visible_text,
          transcribed_value=excluded.transcribed_value,
          uncertain_characters=excluded.uncertain_characters,
          confidence=excluded.confidence,
          is_blank=excluded.is_blank,
          is_unreadable=excluded.is_unreadable,
          cost_usd=excluded.cost_usd,
          cached=excluded.cached,
          updated_at=excluded.updated_at
        """,
        (
            row["page_number"],
            row["card_index"],
            row["field_type"],
            row.get("month"),
            row.get("year"),
            row["crop_path"],
            row.get("image_sha256"),
            row.get("ink_ratio"),
            row.get("exact_visible_text"),
            row.get("transcribed_value"),
            json.dumps(row.get("uncertain_characters") or []),
            row.get("confidence"),
            1 if row.get("is_blank") else 0,
            1 if row.get("is_unreadable") else 0,
            row.get("cost_usd") or 0,
            1 if row.get("cached") else 0,
            _now(),
            _now(),
        ),
    )
    return int(cur.lastrowid or 0)


def run_prototype(
    *,
    start_page: int = 1,
    end_page: int = 10,
    transcribe: bool = False,
    dry_run: bool = False,
    spend_limit_usd: float | None = None,
) -> dict:
    """
    Local CV for pages start..end. Optionally call Vision only on non-empty crops.
    All rows remain review_status=pending (never auto-approved).
    """
    ensure()
    limit = spend_limit_usd if spend_limit_usd is not None else settings.api_spend_limit_usd
    summary = {
        "pages": [],
        "crops_total": 0,
        "crops_nonempty": 0,
        "api_calls": 0,
        "cached_hits": 0,
        "cost_usd": 0.0,
        "transcribe": transcribe,
        "dry_run": dry_run,
        "spend_limit_usd": limit,
    }

    for page in range(start_page, end_page + 1):
        layout_info = layout_page(page)
        page_cost = 0.0
        api_calls = 0
        cached = 0
        with db_session() as conn:
            for crop in layout_info["crops"]:
                ink = float(crop["ink_ratio"])
                empty = ink < settings.ink_ratio_empty
                row = {
                    **crop,
                    "exact_visible_text": None,
                    "transcribed_value": None,
                    "uncertain_characters": [],
                    "confidence": 1.0 if empty else None,
                    "is_blank": empty,
                    "is_unreadable": False,
                    "cost_usd": 0,
                    "cached": False,
                    "image_sha256": None,
                }
                if empty:
                    row["exact_visible_text"] = ""
                    row["transcribed_value"] = None
                    row["is_blank"] = True
                elif transcribe:
                    t, meta = cell_transcribe.transcribe_crop(
                        conn,
                        Path(crop["crop_path"]),
                        crop["field_type"],
                        spend_limit_usd=limit,
                        dry_run=dry_run,
                    )
                    row.update(
                        {
                            "exact_visible_text": t.exact_visible_text,
                            "transcribed_value": t.transcribed_value,
                            "uncertain_characters": t.uncertain_characters,
                            "confidence": t.confidence,
                            "is_blank": t.is_blank,
                            "is_unreadable": t.is_unreadable,
                            "cost_usd": meta.get("cost_usd") or 0,
                            "cached": bool(meta.get("cached")),
                            "image_sha256": meta.get("image_sha256"),
                        }
                    )
                    page_cost += float(meta.get("cost_usd") or 0)
                    if meta.get("cached"):
                        cached += 1
                    elif not meta.get("dry_run"):
                        api_calls += 1
                upsert_field_row(conn, row)

        summary["pages"].append(
            {
                "page": page,
                "cards": layout_info["cards"],
                "crops_total": layout_info["crops_total"],
                "crops_nonempty": layout_info["crops_nonempty"],
                "debug_paths": layout_info["debug_paths"],
            }
        )
        summary["crops_total"] += layout_info["crops_total"]
        summary["crops_nonempty"] += layout_info["crops_nonempty"]
        summary["api_calls"] += api_calls
        summary["cached_hits"] += cached
        summary["cost_usd"] = round(summary["cost_usd"] + page_cost, 6)

    return summary


def list_review_queue(status: str = "pending", limit: int = 200) -> list[dict]:
    ensure()
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT * FROM field_extractions
            WHERE review_status = ?
            ORDER BY page_number, card_index,
              CASE field_type WHEN 'member_no' THEN 0 WHEN 'name' THEN 1 WHEN 'phone' THEN 2 ELSE 3 END,
              year, month, id
            LIMIT ?
            """,
            (status, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def get_field(field_id: int) -> dict | None:
    ensure()
    with db_session() as conn:
        row = conn.execute("SELECT * FROM field_extractions WHERE id=?", (field_id,)).fetchone()
        return dict(row) if row else None


def review_field(
    field_id: int,
    *,
    action: str,
    corrected_value: str | None = None,
    reviewer_note: str | None = None,
) -> dict:
    ensure()
    status_map = {
        "approve": "approved",
        "reject": "rejected",
        "correct": "approved",
        "unreadable": "unreadable",
    }
    if action not in status_map:
        raise ValueError("action must be approve|reject|correct|unreadable")
    with db_session() as conn:
        row = conn.execute("SELECT * FROM field_extractions WHERE id=?", (field_id,)).fetchone()
        if not row:
            raise KeyError(field_id)
        corrected = corrected_value if action == "correct" else row["corrected_value"]
        if action == "unreadable":
            corrected = None
        conn.execute(
            """
            UPDATE field_extractions
            SET review_status=?, corrected_value=?, reviewer_note=?,
                is_unreadable=CASE WHEN ?='unreadable' THEN 1 ELSE is_unreadable END,
                updated_at=?
            WHERE id=?
            """,
            (status_map[action], corrected, reviewer_note, action, _now(), field_id),
        )
        out = conn.execute("SELECT * FROM field_extractions WHERE id=?", (field_id,)).fetchone()
        return dict(out)


def spend_status() -> dict:
    ensure()
    with db_session() as conn:
        spent = float(
            conn.execute("SELECT COALESCE(SUM(cost_usd),0) s FROM transcription_cache").fetchone()["s"]
            or 0
        )
        pending = conn.execute(
            "SELECT COUNT(*) n FROM field_extractions WHERE review_status='pending'"
        ).fetchone()["n"]
        approved = conn.execute(
            "SELECT COUNT(*) n FROM field_extractions WHERE review_status='approved'"
        ).fetchone()["n"]
    return {
        "spent_usd": spent,
        "limit_usd": settings.api_spend_limit_usd,
        "remaining_usd": max(0.0, settings.api_spend_limit_usd - spent),
        "pending_review": pending,
        "approved": approved,
    }
