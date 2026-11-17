from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import Workbook

from ..config import settings
from ..db import db_session


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def _write_csv(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return path
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return path


def _write_xlsx(path: Path, sheets: dict[str, list[dict]]) -> Path:
    wb = Workbook()
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet(title=name[:31])
        if first:
            ws.title = name[:31]
            first = False
        if not rows:
            continue
        headers = list(rows[0].keys())
        ws.append(headers)
        for row in rows:
            ws.append([row.get(h) for h in headers])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def export_all() -> dict[str, str]:
    settings.export_dir.mkdir(parents=True, exist_ok=True)
    stamp = _stamp()
    with db_session() as conn:
        members = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM members ORDER BY CAST(member_no AS INTEGER) ASC, member_no ASC, id ASC"
            ).fetchall()
        ]
        payments = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.*, m.member_no, m.full_name, m.mobile, m.phone
                FROM payments p
                LEFT JOIN members m ON m.id = p.member_id
                ORDER BY CAST(m.member_no AS INTEGER) ASC, m.member_no ASC, p.year, p.month, p.id
                """
            ).fetchall()
        ]
        dues = [
            dict(r)
            for r in conn.execute(
                """
                SELECT
                  m.member_no, m.full_name, m.mobile, m.due_month, m.next_due_year,
                  m.membership_start_month, m.membership_start_year, m.source_page,
                  p.year AS unpaid_year, p.month AS unpaid_month, p.paid
                FROM members m
                LEFT JOIN payments p ON p.member_id = m.id AND p.paid = 0
                WHERE m.next_due_year IS NOT NULL OR p.id IS NOT NULL
                ORDER BY CAST(m.member_no AS INTEGER) ASC, m.member_no ASC, COALESCE(m.next_due_year, p.year), m.due_month
                """
            ).fetchall()
        ]
        review = [
            dict(r)
            for r in conn.execute(
                """
                SELECT rq.*, er.raw_json, er.confidence
                FROM review_queue rq
                LEFT JOIN extraction_results er ON er.id = rq.result_id
                WHERE rq.status = 'open'
                ORDER BY rq.id
                """
            ).fetchall()
        ]

    paths = {
        "all_members.csv": _write_csv(settings.export_dir / f"all_members_{stamp}.csv", members),
        "all_payments.csv": _write_csv(settings.export_dir / f"all_payments_{stamp}.csv", payments),
        "dues.csv": _write_csv(settings.export_dir / f"dues_{stamp}.csv", dues),
        "needs_review.csv": _write_csv(settings.export_dir / f"needs_review_{stamp}.csv", review),
        "bundle.xlsx": _write_xlsx(
            settings.export_dir / f"membership_export_{stamp}.xlsx",
            {
                "members": members,
                "payments": payments,
                "dues": dues,
                "needs_review": review,
            },
        ),
    }
    return {k: str(v) for k, v in paths.items()}
