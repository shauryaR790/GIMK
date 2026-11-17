from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import settings
from .config import settings as app_settings
from .db import db_session
from .models import JobCreate, ReviewDecision
from .services import exports, payment_batch, pdf_ops, pipeline, v2_pipeline
from .services.cost import estimate_cost

app = FastAPI(title="Gymkhana Register Extractor", version="2.0.0-cell")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5174", "http://localhost:5174", "http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

pipeline.ensure_dirs()
v2_pipeline.ensure()
app.mount("/media/original", StaticFiles(directory=str(settings.original_dir)), name="original")
app.mount("/media/preprocessed", StaticFiles(directory=str(settings.preprocessed_dir)), name="preprocessed")
app.mount("/media/crops", StaticFiles(directory=str(settings.crop_dir)), name="crops")
app.mount("/media/layouts", StaticFiles(directory=str(settings.layout_dir)), name="layouts")


class FieldReviewBody(BaseModel):
    action: Literal["approve", "reject", "correct", "unreadable"]
    corrected_value: str | None = None
    reviewer_note: str | None = None


class V2PrototypeBody(BaseModel):
    start_page: int = 1
    end_page: int = 10
    transcribe: bool = False
    dry_run: bool = False
    spend_limit_usd: float | None = Field(default=None, ge=0)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "pdf_exists": settings.pdf_file.exists()}


@app.get("/api/overview")
def overview() -> dict[str, Any]:
    return pipeline.overview()


@app.get("/api/cost")
def cost(pages: int = 10) -> dict[str, Any]:
    return estimate_cost(max(0, pages)).model_dump()


@app.get("/api/pdf")
def pdf_info() -> dict[str, Any]:
    try:
        return pdf_ops.inspect_pdf()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, str(exc)) from exc


@app.post("/api/jobs")
def create_job(body: JobCreate) -> dict[str, Any]:
    return pipeline.create_job(body)


@app.get("/api/jobs")
def jobs() -> list[dict[str, Any]]:
    return pipeline.list_jobs()


@app.get("/api/jobs/{job_id}")
def job(job_id: int) -> dict[str, Any]:
    try:
        return pipeline.get_job(job_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/api/jobs/{job_id}/run")
def run_job(job_id: int, force: bool = False, dry_run: bool = False) -> dict[str, Any]:
    try:
        job = pipeline.get_job(job_id)
        mode = str(job["mode"]).replace("dry_", "")
        if (
            mode in {"extract", "full"}
            and not dry_run
            and not str(job["mode"]).startswith("dry_")
            and not app_settings.allow_legacy_whole_page
        ):
            raise HTTPException(
                403,
                "Legacy whole-page Vision is disabled. Use /api/v2/prototype (cell-level) instead.",
            )
        return pipeline.run_job(job_id, force=force, dry_run=dry_run)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/api/jobs/{job_id}/pause")
def pause_job(job_id: int) -> dict[str, Any]:
    return pipeline.set_job_paused(job_id, True)


@app.post("/api/jobs/{job_id}/resume")
def resume_job(job_id: int, force: bool = False, dry_run: bool = False) -> dict[str, Any]:
    pipeline.set_job_paused(job_id, False)
    return pipeline.run_job(job_id, force=force, dry_run=dry_run)


@app.get("/api/batch1")
def batch1(limit: int = 500) -> dict[str, Any]:
    """First payment-scan batch: flat list with payment years (no sub-resources)."""
    nos = payment_batch.batch1_member_nos(limit=limit)
    lo, hi = payment_batch.batch1_page_span(limit=limit)
    rows: list[dict[str, Any]] = []
    pending_rows: list[dict[str, Any]] = []
    with db_session() as conn:
        for pr in conn.execute(
            """
            SELECT member_no, full_name, mobile, address, notes
            FROM members
            WHERE notes = 'review_pending'
            ORDER BY CAST(member_no AS INTEGER), member_no
            """
        ).fetchall():
            pending_rows.append(
                {
                    "member_no": pr["member_no"],
                    "full_name": pr["full_name"],
                    "mobile": pr["mobile"],
                    "address": pr["address"],
                    "status": "Review pending",
                }
            )
        for mno in nos:
            m = conn.execute(
                """
                SELECT id, member_no, full_name, due_month, membership_start_year,
                       next_due_year, source_page, mobile, phone
                FROM members WHERE member_no=?
                """,
                (mno,),
            ).fetchone()
            if not m:
                continue
            pays = conn.execute(
                """
                SELECT year, paid, amount, month, payment_date
                FROM payments WHERE member_id=? ORDER BY year
                """,
                (m["id"],),
            ).fetchall()
            paid = []
            unpaid = []
            for p in pays:
                item = {
                    "year": p["year"],
                    "amount": p["amount"],
                    "month": p["month"],
                    "payment_date": p["payment_date"],
                }
                if p["paid"]:
                    paid.append(item)
                else:
                    unpaid.append(item)
            rows.append(
                {
                    "member_no": m["member_no"],
                    "full_name": m["full_name"],
                    "due_month": m["due_month"],
                    "start_year_note": m["membership_start_year"],
                    "next_due_year": m["next_due_year"],
                    "source_page": m["source_page"],
                    "paid": paid,
                    "unpaid_years": [u["year"] for u in unpaid if u["year"] is not None],
                }
            )
    audit_path = settings.log_dir / "batch1_audit.json"
    audit = None
    if audit_path.exists():
        try:
            audit = json.loads(audit_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            audit = None
    return {
        "count": len(rows),
        "page_span": {"min": lo, "max": hi},
        "members": rows,
        "review_pending": pending_rows,
        "review_pending_count": len(pending_rows),
        "audit": audit,
    }


@app.get("/api/members")
def members(q: str = "") -> list[dict[str, Any]]:
    needle = f"%{q.strip()}%"
    where = ""
    args: list[Any] = []
    if q.strip():
        where = """
        WHERE IFNULL(m.full_name,'') LIKE ?
           OR IFNULL(m.member_no,'') LIKE ?
           OR IFNULL(m.mobile,'') LIKE ?
           OR IFNULL(m.landline,'') LIKE ?
           OR IFNULL(m.phone,'') LIKE ?
        """
        args = [needle, needle, needle, needle, needle]
    with db_session() as conn:
        rows = conn.execute(
            f"""
            SELECT
              m.*,
              (
                SELECT COUNT(*) FROM payments p
                WHERE p.member_id = m.id AND p.paid = 1
              ) AS paid_count,
              (
                SELECT COUNT(*) FROM payments p
                WHERE p.member_id = m.id AND p.paid = 0
              ) AS unpaid_count,
              (
                SELECT p.amount FROM payments p
                WHERE p.member_id = m.id AND p.paid = 1 AND p.amount IS NOT NULL
                ORDER BY p.year DESC LIMIT 1
              ) AS last_amount,
              (
                SELECT GROUP_CONCAT(p.year) FROM payments p
                WHERE p.member_id = m.id AND p.paid = 1
              ) AS paid_years,
              (
                SELECT GROUP_CONCAT(p.year) FROM payments p
                WHERE p.member_id = m.id AND p.paid = 0
              ) AS unpaid_years
            FROM members m
            {where}
            ORDER BY CAST(m.member_no AS INTEGER) ASC, m.member_no ASC, m.id ASC
            LIMIT 5000
            """,
            args,
        ).fetchall()
        return [dict(r) for r in rows]


@app.get("/api/members/{member_id}")
def member(member_id: int) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Member not found")
        pays = conn.execute(
            "SELECT * FROM payments WHERE member_id = ? ORDER BY year, month, id",
            (member_id,),
        ).fetchall()
        return {"member": dict(row), "payments": [dict(p) for p in pays]}


@app.get("/api/payments")
def payments(year: int | None = None, month: int | None = None, q: str = "") -> list[dict[str, Any]]:
    clauses = []
    args: list[Any] = []
    if year is not None:
        clauses.append("p.year = ?")
        args.append(year)
    if month is not None:
        clauses.append("p.month = ?")
        args.append(month)
    if q.strip():
        clauses.append(
            "(IFNULL(m.full_name,'') LIKE ? OR IFNULL(m.member_no,'') LIKE ? OR IFNULL(m.mobile,'') LIKE ? OR IFNULL(m.phone,'') LIKE ?)"
        )
        needle = f"%{q.strip()}%"
        args.extend([needle, needle, needle, needle])
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    with db_session() as conn:
        rows = conn.execute(
            f"""
            SELECT p.*, m.member_no, m.full_name, m.mobile, m.phone
            FROM payments p
            LEFT JOIN members m ON m.id = p.member_id
            {where}
            ORDER BY CAST(m.member_no AS INTEGER) ASC, m.member_no ASC, p.year, p.month, p.id
            LIMIT 5000
            """,
            args,
        ).fetchall()
        return [dict(r) for r in rows]


@app.get("/api/dues")
def dues() -> list[dict[str, Any]]:
    """Members with a next due year / unpaid year-column entry."""
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT
              m.id,
              m.member_no,
              m.full_name,
              m.mobile,
              m.due_month,
              m.next_due_year,
              m.membership_start_month,
              m.membership_start_year,
              m.source_page,
              p.year AS unpaid_year,
              p.month AS unpaid_month,
              p.amount
            FROM members m
            LEFT JOIN payments p
              ON p.member_id = m.id AND p.paid = 0
             AND (m.next_due_year IS NULL OR p.year = m.next_due_year)
            WHERE m.next_due_year IS NOT NULL OR p.id IS NOT NULL
            ORDER BY CAST(m.member_no AS INTEGER) ASC, m.due_month, COALESCE(m.next_due_year, p.year)
            LIMIT 5000
            """
        ).fetchall()
        return [dict(r) for r in rows]


@app.get("/api/review")
def review_queue() -> list[dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT rq.*, er.raw_json, er.confidence, sp.original_path, sp.preprocessed_path
            FROM review_queue rq
            LEFT JOIN extraction_results er ON er.id = rq.result_id
            LEFT JOIN source_pages sp ON sp.page_number = rq.page_number
            WHERE rq.status = 'open'
            ORDER BY rq.page_number
            """
        ).fetchall()
        return [dict(r) for r in rows]


@app.get("/api/pages/{page_number}")
def page_detail(page_number: int) -> dict[str, Any]:
    with db_session() as conn:
        page = conn.execute("SELECT * FROM source_pages WHERE page_number = ?", (page_number,)).fetchone()
        result = conn.execute(
            "SELECT * FROM extraction_results WHERE page_number = ? ORDER BY id DESC LIMIT 1",
            (page_number,),
        ).fetchone()
        review = conn.execute(
            "SELECT * FROM review_queue WHERE page_number = ? AND status = 'open' ORDER BY id DESC LIMIT 1",
            (page_number,),
        ).fetchone()
    return {
        "page": dict(page) if page else None,
        "result": dict(result) if result else None,
        "review": dict(review) if review else None,
        "original_url": f"/media/original/page_{page_number:04d}.jpg",
        "preprocessed_url": f"/media/preprocessed/page_{page_number:04d}.jpg",
    }


@app.post("/api/review/{review_id}")
def decide_review(review_id: int, body: ReviewDecision) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM review_queue WHERE id = ?", (review_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Review item not found")
        status = "approved" if body.action == "approve" else "rejected" if body.action == "reject" else "open"
        conn.execute(
            """
            UPDATE review_queue
            SET status = ?, corrected_json = ?, reviewer_note = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                status,
                json.dumps(body.corrected) if body.corrected is not None else row["corrected_json"],
                body.reviewer_note,
                review_id,
            ),
        )
        if body.action == "approve" and row["result_id"]:
            conn.execute(
                "UPDATE extraction_results SET needs_review = 0, status = 'approved' WHERE id = ?",
                (row["result_id"],),
            )
        updated = conn.execute("SELECT * FROM review_queue WHERE id = ?", (review_id,)).fetchone()
        return dict(updated)


@app.post("/api/exports")
def run_exports() -> dict[str, str]:
    return exports.export_all()


@app.get("/api/exports/download")
def download_export(path: str) -> FileResponse:
    file = Path(path)
    if not file.is_file() or settings.export_dir.resolve() not in file.resolve().parents:
        raise HTTPException(404, "Export not found")
    return FileResponse(file)


# --- v2 cell-level prototype ---


@app.get("/api/v2/estimate")
def v2_estimate(pages: int = 10) -> dict[str, Any]:
    return v2_pipeline.estimate_v2(max(1, pages))


@app.get("/api/v2/spend")
def v2_spend() -> dict[str, Any]:
    return v2_pipeline.spend_status()


@app.post("/api/v2/layout/{page_number}")
def v2_layout(page_number: int) -> dict[str, Any]:
    try:
        return v2_pipeline.layout_page(page_number)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, str(exc)) from exc


@app.post("/api/v2/prototype")
def v2_prototype(body: V2PrototypeBody) -> dict[str, Any]:
    if body.transcribe and not body.dry_run and not app_settings.openai_api_key:
        raise HTTPException(400, "OPENAI_API_KEY required for --transcribe")
    try:
        return v2_pipeline.run_prototype(
            start_page=body.start_page,
            end_page=body.end_page,
            transcribe=body.transcribe,
            dry_run=body.dry_run,
            spend_limit_usd=body.spend_limit_usd,
        )
    except RuntimeError as exc:
        raise HTTPException(402, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, str(exc)) from exc


@app.get("/api/v2/fields")
def v2_fields(status: str = "pending", limit: int = 200) -> list[dict[str, Any]]:
    return v2_pipeline.list_review_queue(status=status, limit=limit)


@app.get("/api/v2/fields/{field_id}")
def v2_field(field_id: int) -> dict[str, Any]:
    row = v2_pipeline.get_field(field_id)
    if not row:
        raise HTTPException(404, "Field not found")
    crop = Path(row["crop_path"])
    row["crop_url"] = f"/media/crops/{crop.name}"
    return row


@app.post("/api/v2/fields/{field_id}/review")
def v2_review(field_id: int, body: FieldReviewBody) -> dict[str, Any]:
    try:
        return v2_pipeline.review_field(
            field_id,
            action=body.action,
            corrected_value=body.corrected_value,
            reviewer_note=body.reviewer_note,
        )
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
