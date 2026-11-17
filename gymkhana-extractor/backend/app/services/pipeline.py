from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone

from ..config import settings
from ..db import db_session, init_db
from ..models import JobCreate, MemberExtraction, PageExtraction
from . import pdf_ops, preprocess, vision
from .cost import estimate_cost

logger = logging.getLogger("extractor")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_dirs() -> None:
    for path in (
        settings.data_dir,
        settings.original_dir,
        settings.preprocessed_dir,
        settings.export_dir,
        settings.log_dir,
    ):
        path.mkdir(parents=True, exist_ok=True)
    init_db()


def setup_logging() -> None:
    ensure_dirs()
    log_file = settings.log_dir / "extractor.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(log_file, encoding="utf-8"), logging.StreamHandler()],
    )


def create_job(payload: JobCreate) -> dict:
    ensure_dirs()
    total = pdf_ops.page_count()
    end = payload.end_page or total
    end = min(max(end, 1), total)
    start = min(max(payload.start_page, 1), end)
    pages = end - start + 1
    est = estimate_cost(pages if payload.mode in {"extract", "full"} and not payload.dry_run else 0)
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO extraction_jobs
              (name, mode, status, start_page, end_page, current_page, completed_pages, failed_pages, paused, estimated_cost_usd, created_at, updated_at)
            VALUES (?, ?, 'queued', ?, ?, NULL, 0, 0, 0, ?, ?, ?)
            """,
            (
                payload.name,
                "dry_" + payload.mode if payload.dry_run else payload.mode,
                start,
                end,
                est.est_usd if payload.mode in {"extract", "full"} and not payload.dry_run else 0,
                _now(),
                _now(),
            ),
        )
        job_id = int(cur.lastrowid)
    return get_job(job_id)


def get_job(job_id: int) -> dict:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM extraction_jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise KeyError(f"Job {job_id} not set")
        return dict(row)


def list_jobs() -> list[dict]:
    with db_session() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM extraction_jobs ORDER BY id DESC").fetchall()]


def set_job_paused(job_id: int, paused: bool) -> dict:
    with db_session() as conn:
        conn.execute(
            "UPDATE extraction_jobs SET paused = ?, status = ?, updated_at = ? WHERE id = ?",
            (1 if paused else 0, "paused" if paused else "running", _now(), job_id),
        )
    return get_job(job_id)


def clear_extraction_range(start_page: int, end_page: int) -> None:
    """Remove prior Vision rows for a page range so a force re-extract can replace them."""
    ensure_dirs()
    with db_session() as conn:
        pages = list(range(start_page, end_page + 1))
        if not pages:
            return
        placeholders = ",".join("?" * len(pages))
        member_rows = conn.execute(
            f"SELECT id, verified FROM members WHERE source_page IN ({placeholders})",
            pages,
        ).fetchall()
        unverified_ids = [int(r["id"]) for r in member_rows if not int(r["verified"] or 0)]
        all_member_ids = [int(r["id"]) for r in member_rows]
        if all_member_ids:
            mph = ",".join("?" * len(all_member_ids))
            conn.execute(f"DELETE FROM payments WHERE member_id IN ({mph})", all_member_ids)
        if unverified_ids:
            uph = ",".join("?" * len(unverified_ids))
            conn.execute(f"DELETE FROM members WHERE id IN ({uph})", unverified_ids)
        conn.execute(f"DELETE FROM payments WHERE source_page IN ({placeholders})", pages)
        result_ids = [
            int(r["id"])
            for r in conn.execute(
                f"SELECT id FROM extraction_results WHERE page_number IN ({placeholders})",
                pages,
            ).fetchall()
        ]
        if result_ids:
            rph = ",".join("?" * len(result_ids))
            conn.execute(f"DELETE FROM review_queue WHERE result_id IN ({rph})", result_ids)
        conn.execute(f"DELETE FROM review_queue WHERE page_number IN ({placeholders})", pages)
        conn.execute(f"DELETE FROM extraction_results WHERE page_number IN ({placeholders})", pages)
        conn.execute(
            f"""
            UPDATE source_pages
            SET extract_status = 'pending', error = NULL, updated_at = ?
            WHERE page_number IN ({placeholders})
            """,
            [_now(), *pages],
        )


def _upsert_page(
    conn,
    page_number: int,
    *,
    original: str | None = None,
    preprocessed: str | None = None,
    width: int | None = None,
    height: int | None = None,
    rotation: int = 0,
    preprocess_status: str | None = None,
    extract_status: str | None = None,
    error: str | None = None,
) -> None:
    existing = conn.execute("SELECT id FROM source_pages WHERE page_number = ?", (page_number,)).fetchone()
    if existing:
        fields = []
        values: list = []
        mapping = {
            "original_path": original,
            "preprocessed_path": preprocessed,
            "width_px": width,
            "height_px": height,
            "rotation_applied": rotation,
            "preprocess_status": preprocess_status,
            "extract_status": extract_status,
            "error": error,
        }
        for key, value in mapping.items():
            if value is not None:
                fields.append(f"{key} = ?")
                values.append(value)
        fields.append("updated_at = ?")
        values.append(_now())
        values.append(page_number)
        conn.execute(f"UPDATE source_pages SET {', '.join(fields)} WHERE page_number = ?", values)
    else:
        conn.execute(
            """
            INSERT INTO source_pages
              (page_number, width_px, height_px, rotation_applied, original_path, preprocessed_path, preprocess_status, extract_status, error, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                page_number,
                width,
                height,
                rotation,
                original,
                preprocessed,
                preprocess_status or "pending",
                extract_status or "pending",
                error,
                _now(),
            ),
        )


def _normalize_member_no(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    digits = "".join(ch for ch in text if ch.isdigit())
    if digits and digits.isdigit() and len(digits) <= 4:
        return digits.zfill(3) if len(digits) <= 3 else digits
    return text


def _classify_phones(landline: str | None, mobile: str | None) -> tuple[str | None, str | None]:
    """Prefer shape-based mobile vs landline; swap if model swapped them."""

    def digits(v: str | None) -> str:
        return "".join(ch for ch in str(v or "") if ch.isdigit())

    a, b = digits(landline) or None, digits(mobile) or None

    def is_mobile(n: str | None) -> bool:
        return bool(n and len(n) == 10 and n[0] in "6789")

    def is_landline(n: str | None) -> bool:
        return bool(n and (len(n) < 10 or n.startswith(("0", "232", "079"))))

    # If only one provided, classify it
    if a and not b:
        return (None, a) if is_mobile(a) else (a, None)
    if b and not a:
        return (None, b) if is_mobile(b) else (b, None)
    if a and b:
        if is_mobile(a) and not is_mobile(b):
            return b, a
        if is_mobile(b) and not is_mobile(a):
            return a, b
        if is_landline(a) and is_mobile(b):
            return a, b
        if is_landline(b) and is_mobile(a):
            return b, a
    return landline, mobile


def _persist_member(
    conn,
    page_number: int,
    result_id: int,
    member: MemberExtraction,
) -> int | None:
    landline, mobile = _classify_phones(
        (member.landline or "").strip() or None,
        (member.mobile or "").strip() or None,
    )
    member_no = _normalize_member_no(member.member_no)
    full_name = (member.full_name or "").strip() or None
    address = (member.address or "").strip() or None

    due_month = member.due_month
    next_due_year = member.next_due_year
    if due_month is None:
        for entry in member.year_entries:
            if entry.due_month is not None:
                due_month = entry.due_month
                break
    if next_due_year is None:
        unpaid_years = sorted(
            e.column_year for e in member.year_entries if e.column_year is not None and not e.paid
        )
        if unpaid_years:
            next_due_year = unpaid_years[0]

    if not (member_no or full_name or mobile or landline):
        return None

    existing = None
    if member_no:
        existing = conn.execute(
            "SELECT id, verified FROM members WHERE member_no = ?",
            (member_no,),
        ).fetchone()
        if not existing:
            # also match unpadded forms already in DB
            bare = member_no.lstrip("0") or "0"
            existing = conn.execute(
                "SELECT id, verified FROM members WHERE CAST(member_no AS INTEGER) = ? AND member_no IS NOT NULL",
                (int(bare),),
            ).fetchone()

    if existing:
        member_id = int(existing["id"])
        verified = int(existing["verified"] or 0)
        existing_full = conn.execute("SELECT * FROM members WHERE id=?", (member_id,)).fetchone()
        existing_page = int(existing_full["source_page"] or 0) if existing_full else 0
        existing_name = (existing_full["full_name"] or "").strip() if existing_full else ""
        # First write wins for identity when another page claims the same M.No with a different name
        same_page = existing_page == page_number
        name_conflict = bool(
            existing_name
            and full_name
            and existing_name.casefold() != full_name.casefold()
            and not same_page
        )
        if verified or name_conflict:
            if name_conflict:
                conn.execute(
                    """
                    INSERT INTO review_queue (page_number, result_id, reason, status, created_at, updated_at)
                    VALUES (?, ?, ?, 'open', ?, ?)
                    """,
                    (
                        page_number,
                        result_id,
                        f"member_no_conflict {member_no}: keep '{existing_name}' from p{existing_page}; ignored '{full_name}' from p{page_number}",
                        _now(),
                        _now(),
                    ),
                )
            # Do not overwrite identity or wipe payments owned by the earlier page
            return member_id
        conn.execute(
            """
            UPDATE members SET
              member_no = COALESCE(?, member_no),
              full_name = COALESCE(?, full_name),
              address = COALESCE(?, address),
              landline = COALESCE(?, landline),
              mobile = COALESCE(?, mobile),
              phone = COALESCE(?, phone),
              membership_start_month = COALESCE(?, membership_start_month),
              membership_start_year = COALESCE(?, membership_start_year),
              due_month = COALESCE(?, due_month),
              next_due_year = ?,
              notes = COALESCE(?, notes),
              source_page = ?,
              confidence = ?,
              updated_at = ?
            WHERE id = ?
            """,
            (
                member_no,
                full_name if full_name else None,
                address if address else None,
                landline,
                mobile,
                mobile or landline,
                member.membership_start_month,
                member.membership_start_year,
                due_month,
                next_due_year,
                member.handwritten_notes,
                page_number,
                member.overall_confidence,
                _now(),
                member_id,
            ),
        )
        conn.execute("DELETE FROM payments WHERE member_id = ?", (member_id,))
    else:
        cur = conn.execute(
            """
            INSERT INTO members (
              member_no, full_name, address, landline, mobile, phone,
              membership_start_month, membership_start_year, due_month, next_due_year,
              notes, source_page, confidence, verified, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                member_no,
                full_name,
                address,
                landline,
                mobile,
                mobile or landline,
                member.membership_start_month,
                member.membership_start_year,
                due_month,
                next_due_year,
                member.handwritten_notes,
                page_number,
                member.overall_confidence,
                _now(),
                _now(),
            ),
        )
        member_id = int(cur.lastrowid)

    for entry in member.year_entries:
        if entry.column_year is None:
            continue
        # Hard guard: never store invented payments
        amount = entry.amount
        if amount is not None and amount <= 0:
            amount = None
        paid = bool(entry.paid) and amount is not None
        # Undated "paid" amounts are the usual hallucination pattern — reject
        if paid and not (entry.payment_date or "").strip():
            paid = False
            amount = None
        if amount is None:
            paid = False
        # Drop unpaid blank year columns with no due mark — reduces noise from invented rows
        if not paid and amount is None and entry.due_month is None and not (entry.notes or entry.payment_date):
            continue
        try:
            conn.execute(
                """
                INSERT INTO payments
                  (member_id, amount, paid, payment_date, month, year, notes, source_page, confidence, verified, raw_result_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    member_id,
                    amount,
                    1 if paid else 0,
                    entry.payment_date if paid else None,
                    entry.due_month or due_month,
                    entry.column_year,
                    entry.notes,
                    page_number,
                    entry.confidence,
                    result_id,
                    _now(),
                    _now(),
                ),
            )
        except Exception:
            pass
    return member_id


def _persist_extraction(conn, job_id: int, page_number: int, extraction: PageExtraction, meta: dict) -> int:
    needs_review = bool(
        extraction.needs_review
        or extraction.uncertain_fields
        or any(m.needs_review or m.uncertain_fields for m in extraction.members)
    )
    confidences = [m.overall_confidence for m in extraction.members if m.overall_confidence is not None]
    if extraction.overall_confidence is not None:
        confidences.append(extraction.overall_confidence)
    page_confidence = min(confidences) if confidences else extraction.overall_confidence

    cur = conn.execute(
        """
        INSERT INTO extraction_results
          (job_id, page_number, raw_json, model, prompt_tokens, completion_tokens, cost_usd, confidence, needs_review, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'extracted', ?)
        ON CONFLICT(job_id, page_number) DO UPDATE SET
          raw_json=excluded.raw_json,
          model=excluded.model,
          prompt_tokens=excluded.prompt_tokens,
          completion_tokens=excluded.completion_tokens,
          cost_usd=excluded.cost_usd,
          confidence=excluded.confidence,
          needs_review=excluded.needs_review,
          status='extracted',
          created_at=excluded.created_at
        """,
        (
            job_id,
            page_number,
            json.dumps(extraction.model_dump(), ensure_ascii=False),
            meta.get("model"),
            meta.get("prompt_tokens"),
            meta.get("completion_tokens"),
            meta.get("cost_usd"),
            page_confidence,
            1 if needs_review else 0,
            _now(),
        ),
    )
    result_id = int(
        cur.lastrowid
        or conn.execute(
            "SELECT id FROM extraction_results WHERE job_id = ? AND page_number = ?",
            (job_id, page_number),
        ).fetchone()["id"]
    )

    if needs_review:
        reasons = list(extraction.uncertain_fields)
        for m in extraction.members:
            reasons.extend(m.uncertain_fields)
        reason = ", ".join(dict.fromkeys(reasons)) or "low_confidence"
        conn.execute(
            """
            INSERT INTO review_queue (page_number, result_id, reason, status, created_at, updated_at)
            VALUES (?, ?, ?, 'open', ?, ?)
            """,
            (page_number, result_id, reason, _now(), _now()),
        )

    # Drop prior members that were wrongly attributed solely to this page when re-extracting
    # (e.g. old single-card extract of 003 on a dual 002+003 page).
    for member in extraction.members:
        _persist_member(conn, page_number, result_id, member)
    return result_id



def process_page(
    job_id: int,
    page_number: int,
    *,
    mode: str,
    dry_run: bool,
    force: bool,
) -> dict:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM source_pages WHERE page_number = ?", (page_number,)).fetchone()
        if row and not force:
            if mode == "preprocess" and row["preprocess_status"] == "done":
                return {"page": page_number, "skipped": True, "reason": "already_preprocessed"}
            if mode in {"extract", "full"} and row["extract_status"] == "done" and mode != "preprocess":
                if mode == "extract" or row["preprocess_status"] == "done":
                    return {"page": page_number, "skipped": True, "reason": "already_extracted"}

    original = settings.original_dir / f"page_{page_number:04d}.jpg"
    pre = settings.preprocessed_dir / f"page_{page_number:04d}.jpg"
    if not original.exists():
        png = settings.original_dir / f"page_{page_number:04d}.png"
        if png.exists():
            original = png
    if not pre.exists():
        png = settings.preprocessed_dir / f"page_{page_number:04d}.png"
        if png.exists():
            pre = png
    result: dict = {"page": page_number}

    try:
        if mode in {"preprocess", "full"}:
            if force or not original.exists():
                pdf_ops.render_page(page_number, out_dir=settings.original_dir)
            pre_path, meta = preprocess.preprocess_image(original, pre)
            with db_session() as conn:
                _upsert_page(
                    conn,
                    page_number,
                    original=str(original),
                    preprocessed=str(pre_path),
                    width=meta["width"],
                    height=meta["height"],
                    rotation=meta["rotation_applied"],
                    preprocess_status="done",
                    error=None,
                )
            result["preprocess"] = meta

        if mode in {"extract", "full"}:
            image = pre if pre.exists() else original
            if not image.exists():
                pdf_ops.render_page(page_number)
                preprocess.preprocess_image(original, pre)
                image = pre
            extraction, meta = vision.extract_page(image, dry_run=dry_run)
            with db_session() as conn:
                _persist_extraction(conn, job_id, page_number, extraction, meta)
                _upsert_page(conn, page_number, extract_status="done", error=None)
                conn.execute(
                    "UPDATE extraction_jobs SET actual_cost_usd = COALESCE(actual_cost_usd,0) + ?, updated_at = ? WHERE id = ?",
                    (meta.get("cost_usd") or 0, _now(), job_id),
                )
            result["extraction"] = extraction.model_dump()
            result["usage"] = meta
        return result
    except Exception as exc:  # noqa: BLE001
        logger.exception("Page %s failed", page_number)
        with db_session() as conn:
            status_field = "preprocess_status" if mode == "preprocess" else "extract_status"
            _upsert_page(
                conn,
                page_number,
                preprocess_status="failed" if mode in {"preprocess", "full"} else None,
                extract_status="failed" if mode in {"extract", "full"} else None,
                error=str(exc),
            )
            conn.execute(
                f"UPDATE source_pages SET {status_field} = 'failed', error = ?, updated_at = ? WHERE page_number = ?",
                (str(exc), _now(), page_number),
            )
        raise


def run_job(job_id: int, *, force: bool = False, dry_run: bool = False) -> dict:
    setup_logging()
    job = get_job(job_id)
    mode = job["mode"].replace("dry_", "")
    dry = dry_run or str(job["mode"]).startswith("dry_")
    if force and mode in {"extract", "full"}:
        clear_extraction_range(int(job["start_page"]), int(job["end_page"]))
    with db_session() as conn:
        conn.execute(
            "UPDATE extraction_jobs SET status = 'running', paused = 0, updated_at = ? WHERE id = ?",
            (_now(), job_id),
        )

    for page in range(int(job["start_page"]), int(job["end_page"]) + 1):
        job = get_job(job_id)
        if job["paused"]:
            with db_session() as conn:
                conn.execute(
                    "UPDATE extraction_jobs SET status = 'paused', current_page = ?, updated_at = ? WHERE id = ?",
                    (page, _now(), job_id),
                )
            return get_job(job_id)
        with db_session() as conn:
            conn.execute(
                "UPDATE extraction_jobs SET current_page = ?, updated_at = ? WHERE id = ?",
                (page, _now(), job_id),
            )
        try:
            process_page(job_id, page, mode=mode, dry_run=dry, force=force)
            with db_session() as conn:
                conn.execute(
                    "UPDATE extraction_jobs SET completed_pages = completed_pages + 1, updated_at = ? WHERE id = ?",
                    (_now(), job_id),
                )
        except Exception:
            with db_session() as conn:
                conn.execute(
                    "UPDATE extraction_jobs SET failed_pages = failed_pages + 1, updated_at = ? WHERE id = ?",
                    (_now(), job_id),
                )
            time.sleep(0.2)
            continue

    with db_session() as conn:
        conn.execute(
            "UPDATE extraction_jobs SET status = 'completed', updated_at = ? WHERE id = ?",
            (_now(), job_id),
        )
    return get_job(job_id)


def overview() -> dict:
    ensure_dirs()
    with db_session() as conn:
        members = conn.execute("SELECT COUNT(*) AS n FROM members").fetchone()["n"]
        payments = conn.execute("SELECT COUNT(*) AS n FROM payments").fetchone()["n"]
        unpaid = conn.execute("SELECT COUNT(*) AS n FROM payments WHERE paid = 0").fetchone()["n"]
        verified = conn.execute("SELECT COUNT(*) AS n FROM members WHERE verified = 1").fetchone()["n"]
        review = conn.execute("SELECT COUNT(*) AS n FROM review_queue WHERE status = 'open'").fetchone()["n"]
        failed = conn.execute(
            "SELECT COUNT(*) AS n FROM source_pages WHERE preprocess_status = 'failed' OR extract_status = 'failed'"
        ).fetchone()["n"]
        pages_done = conn.execute(
            "SELECT COUNT(*) AS n FROM source_pages WHERE extract_status = 'done'"
        ).fetchone()["n"]
        info = pdf_ops.inspect_pdf()
    return {
        "pdf": info,
        "members": members,
        "payments": payments,
        "unpaid_dues": unpaid,
        "verified_members": verified,
        "needs_review": review,
        "failed_pages": failed,
        "extracted_pages": pages_done,
        "cost_estimate_full": estimate_cost(info["page_count"]).model_dump(),
        "cost_estimate_10": estimate_cost(10).model_dump(),
        "cost_estimate_50": estimate_cost(50).model_dump(),
    }
