"""Batch payment sync: seed 1627 roster, scan register pages for payments only."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import cv2

from ..config import settings
from ..db import db_session, init_db
from . import cv_layout, payment_extract, pdf_ops

ROSTER_PATH = settings.root.parent / "server" / "roster" / "members-roster-2013.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _pad_no(gr: str | int) -> str:
    digits = "".join(ch for ch in str(gr) if ch.isdigit())
    if not digits:
        return str(gr)
    return digits.zfill(3) if len(digits) <= 3 else digits


def load_roster_nos(roster_path: Path | None = None) -> set[str]:
    path = roster_path or ROSTER_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    members = data["members"] if isinstance(data, dict) else data
    return {_pad_no(m.get("gr") or "") for m in members if m.get("gr") is not None}


def seed_roster(roster_path: Path | None = None) -> dict:
    init_db()
    path = roster_path or ROSTER_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    members = data["members"] if isinstance(data, dict) else data
    inserted = 0
    updated = 0
    with db_session() as conn:
        for m in members:
            no = _pad_no(m.get("gr") or "")
            name = (m.get("name") or "").strip() or None
            mobile = (m.get("mobile") or "").strip() or None
            addr = (m.get("address") or "").strip() or None
            existing = conn.execute("SELECT id FROM members WHERE member_no=?", (no,)).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE members SET full_name=COALESCE(?, full_name), mobile=COALESCE(?, mobile),
                      phone=COALESCE(?, phone), address=COALESCE(?, address), updated_at=?
                    WHERE id=?
                    """,
                    (name, mobile, mobile, addr, _now(), existing["id"]),
                )
                updated += 1
            else:
                conn.execute(
                    """
                    INSERT INTO members (
                      member_no, full_name, address, landline, mobile, phone,
                      membership_start_month, membership_start_year, due_month, next_due_year,
                      notes, source_page, confidence, verified, created_at, updated_at
                    ) VALUES (?, ?, ?, NULL, ?, ?, NULL, NULL, NULL, NULL, ?, NULL, 1, 1, ?, ?)
                    """,
                    (no, name, addr, mobile, mobile, f"roster:{m.get('source')}", _now(), _now()),
                )
                inserted += 1
    return {"roster": len(members), "inserted": inserted, "updated": updated, "path": str(path)}


def wipe_bad_payment_run() -> dict:
    """Clear polluted payment_scans / payments from the failed low-detail M.No run."""
    init_db()
    roster = load_roster_nos()
    with db_session() as conn:
        scans = conn.execute("SELECT count(*) AS n FROM payment_scans").fetchone()["n"]
        pays = conn.execute("SELECT count(*) AS n FROM payments").fetchone()["n"]
        conn.execute("DELETE FROM payment_scans")
        conn.execute("DELETE FROM payments")
        deleted = 0
        for row in conn.execute("SELECT id, member_no FROM members").fetchall():
            mno = str(row["member_no"])
            if mno not in roster:
                conn.execute("DELETE FROM members WHERE id=?", (row["id"],))
                deleted += 1
        conn.execute(
            """
            UPDATE members SET due_month=NULL, membership_start_year=NULL,
              membership_start_month=NULL, next_due_year=NULL, source_page=NULL, updated_at=?
            """,
            (_now(),),
        )
    return {"cleared_scans": scans, "cleared_payments": pays, "deleted_junk_members": deleted}


def scanned_member_nos() -> set[str]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT DISTINCT member_no FROM payment_scans WHERE status='scanned'"
        ).fetchall()
        return {str(r["member_no"]) for r in rows}


def batch1_member_nos(limit: int = 500) -> list[str]:
    """First N members payment-scanned (by earliest scan time)."""
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT member_no FROM payment_scans
            WHERE status='scanned'
            GROUP BY member_no
            ORDER BY MIN(created_at) ASC, CAST(member_no AS INTEGER) ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [str(r["member_no"]) for r in rows]


def batch1_page_span(limit: int = 500) -> tuple[int, int]:
    nos = batch1_member_nos(limit)
    if not nos:
        return 1, 1
    with db_session() as conn:
        placeholders = ",".join("?" * len(nos))
        row = conn.execute(
            f"""
            SELECT MIN(page_number) AS lo, MAX(page_number) AS hi
            FROM payment_scans
            WHERE status='scanned' AND member_no IN ({placeholders})
            """,
            nos,
        ).fetchone()
        return int(row["lo"] or 1), int(row["hi"] or 1)


def audit_batch1_data(limit: int = 500) -> dict:
    """Offline data-quality audit of batch-1 members (no Vision)."""
    nos = batch1_member_nos(limit)
    roster = load_roster_nos()
    issues: list[dict] = []
    ok = 0
    with db_session() as conn:
        for mno in nos:
            m = conn.execute(
                "SELECT id, full_name, due_month, membership_start_year, next_due_year, source_page FROM members WHERE member_no=?",
                (mno,),
            ).fetchone()
            if not m:
                issues.append({"member_no": mno, "issue": "missing_member_row"})
                continue
            pays = conn.execute(
                "SELECT year, paid, amount, month FROM payments WHERE member_id=? ORDER BY year",
                (m["id"],),
            ).fetchall()
            flags = []
            if mno not in roster:
                flags.append("not_in_roster")
            if not pays:
                flags.append("no_payment_rows")
            paid = [p for p in pays if p["paid"]]
            for p in paid:
                if not p["amount"]:
                    flags.append(f"paid_no_amount_{p['year']}")
                if not p["month"]:
                    flags.append(f"paid_no_month_{p['year']}")
            if paid and not m["due_month"]:
                flags.append("has_paid_but_no_due_month")
            name = (m["full_name"] or "").strip()
            if not name:
                flags.append("no_name")
            elif any(
                x in name.lower()
                for x in ("manager", "bank", "corporation", "limited", "ltd", "director", "company")
            ):
                flags.append("name_looks_institutional")
            if flags:
                issues.append(
                    {
                        "member_no": mno,
                        "name": name,
                        "page": m["source_page"],
                        "issues": flags,
                        "paid_years": [p["year"] for p in paid],
                    }
                )
            else:
                ok += 1
    lo, hi = batch1_page_span(limit)
    # Roster gaps in low band that never got scanned at all
    scanned_all = scanned_member_nos()
    low_missing = [
        n
        for n in roster_member_nos()
        if int("".join(ch for ch in n if ch.isdigit()) or 0) <= 100 and n not in scanned_all
    ]
    return {
        "batch1_count": len(nos),
        "page_span": {"min": lo, "max": hi},
        "clean": ok,
        "with_issues": len(issues),
        "issues": issues,
        "roster_missing_low_001_100": low_missing,
        "member_nos": nos,
    }


def roster_member_nos() -> list[str]:
    return sorted(load_roster_nos(), key=lambda x: int("".join(ch for ch in x if ch.isdigit()) or 0))


def _persist_payment_result(conn, page: int, card_index: int, result, cost: float, roster: set[str]) -> str | None:
    raw_no = (result.member_no or "").strip()
    member_no = payment_extract.normalize_member_no(raw_no)
    if not member_no:
        return None
    # Force roster match (int equality)
    if member_no not in roster:
        as_int = int(member_no)
        matched = None
        for cand in roster:
            if int("".join(ch for ch in cand if ch.isdigit()) or 0) == as_int:
                matched = cand
                break
        if not matched:
            conn.execute(
                """
                INSERT INTO payment_scans (member_no, page_number, card_index, raw_json, start_year_note, due_month, cost_usd, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'unmatched', ?)
                ON CONFLICT(member_no, page_number, card_index) DO UPDATE SET
                  raw_json=excluded.raw_json, cost_usd=excluded.cost_usd, status='unmatched'
                """,
                (
                    member_no,
                    page,
                    card_index,
                    json.dumps(result.model_dump(), ensure_ascii=False),
                    result.start_year_note,
                    result.due_month,
                    cost,
                    _now(),
                ),
            )
            return None
        member_no = matched

    row = conn.execute("SELECT id FROM members WHERE member_no=?", (member_no,)).fetchone()
    if not row:
        return None

    mid = int(row["id"])
    due_month = result.due_month  # arrow END = when due
    start_year = result.start_year_note
    card_name = (getattr(result, "member_name", None) or "").strip() or None
    unpaid_years = sorted(p.year for p in result.payments if p.year and not p.paid)
    paid_years = sorted(p.year for p in result.payments if p.year and p.paid)
    next_due = unpaid_years[0] if unpaid_years else (paid_years[-1] + 1 if paid_years else None)

    # Prefer person name from card sticky note over roster bank/company titles
    if card_name:
        conn.execute(
            """
            UPDATE members SET
              full_name=?,
              due_month=COALESCE(?, due_month),
              membership_start_year=COALESCE(?, membership_start_year),
              membership_start_month=COALESCE(?, membership_start_month),
              next_due_year=?,
              source_page=?,
              updated_at=?
            WHERE id=?
            """,
            (
                card_name,
                due_month,
                start_year,
                due_month if start_year else None,
                next_due,
                page,
                _now(),
                mid,
            ),
        )
    else:
        conn.execute(
            """
            UPDATE members SET
              due_month=COALESCE(?, due_month),
              membership_start_year=COALESCE(?, membership_start_year),
              membership_start_month=COALESCE(?, membership_start_month),
              next_due_year=?,
              source_page=?,
              updated_at=?
            WHERE id=?
            """,
            (due_month, start_year, due_month if start_year else None, next_due, page, _now(), mid),
        )
    conn.execute("DELETE FROM payments WHERE member_id=?", (mid,))
    for p in result.payments:
        if p.year is None:
            continue
        # payments.month = filled box (when they paid); members.due_month = arrow end
        paid_month = getattr(p, "paid_month", None) or p.due_month
        conn.execute(
            """
            INSERT INTO payments (
              member_id, amount, paid, payment_date, month, year, notes, source_page,
              confidence, verified, raw_result_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?)
            """,
            (
                mid,
                p.amount,
                1 if p.paid else 0,
                p.payment_date,
                paid_month if p.paid else None,
                p.year,
                None,
                page,
                result.confidence,
                _now(),
                _now(),
            ),
        )

    conn.execute(
        """
        INSERT INTO payment_scans (member_no, page_number, card_index, raw_json, start_year_note, due_month, cost_usd, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'scanned', ?)
        ON CONFLICT(member_no, page_number, card_index) DO UPDATE SET
          raw_json=excluded.raw_json,
          start_year_note=excluded.start_year_note,
          due_month=excluded.due_month,
          cost_usd=excluded.cost_usd,
          status='scanned'
        """,
        (
            member_no,
            page,
            card_index,
            json.dumps(result.model_dump(), ensure_ascii=False),
            start_year,
            due_month,
            cost,
            _now(),
        ),
    )
    return member_no


def run_batch(
    *,
    target_new: int = 500,
    start_page: int = 1,
    max_page: int = 757,
    dry_run: bool = False,
    spend_limit_usd: float = 3.0,
) -> dict:
    init_db()
    seed = seed_roster()
    roster = load_roster_nos()
    already = scanned_member_nos() & roster
    remaining = [n for n in roster_member_nos() if n not in already]

    summary = {
        "seed": seed,
        "already_scanned": len(already),
        "roster_total": len(roster),
        "remaining_before": len(remaining),
        "target_new": target_new,
        "scanned_this_batch": [],
        "pages_done": [],
        "failed_pages": [],
        "cost_usd": 0.0,
        "unmatched_stamps": [],
        "skipped_duplicate": 0,
        "skipped_already": 0,
        "off_roster": 0,
    }

    new_count = 0
    for page in range(start_page, max_page + 1):
        if new_count >= target_new:
            break
        if summary["cost_usd"] >= spend_limit_usd:
            summary["stopped"] = f"spend_limit ${spend_limit_usd}"
            break

        original = settings.original_dir / f"page_{page:04d}.png"
        if not original.exists():
            jpg = settings.original_dir / f"page_{page:04d}.jpg"
            if jpg.exists():
                original = jpg
            else:
                try:
                    original = pdf_ops.render_page(page, out_dir=settings.original_dir)
                except Exception as exc:  # noqa: BLE001
                    summary["failed_pages"].append({"page": page, "error": f"render:{exc}"})
                    continue

        try:
            bgr = cv2.imread(str(original))
            if bgr is None:
                raise ValueError("imread failed")
            warped = cv_layout._perspective_warp(bgr)
            oriented, _ = cv_layout.correct_orientation(warped)
            cards = cv_layout.split_cards(oriented)
        except Exception as exc:  # noqa: BLE001
            summary["failed_pages"].append({"page": page, "error": f"layout:{exc}"})
            continue

        page_members = []
        for idx, (card_img, _box) in enumerate(cards):
            if new_count >= target_new:
                break
            if summary["cost_usd"] >= spend_limit_usd:
                summary["stopped"] = f"spend_limit ${spend_limit_usd}"
                break
            try:
                result, meta = payment_extract.extract_payments_from_card(
                    card_img,
                    dry_run=dry_run,
                    skip_grid_if_mno=already,
                    roster_nos=roster,
                )
                cost = float(meta.get("cost_usd") or 0)
                summary["cost_usd"] = round(summary["cost_usd"] + cost, 6)

                if meta.get("off_roster"):
                    summary["off_roster"] += 1
                    summary["unmatched_stamps"].append(
                        {"page": page, "card": idx, "raw_mno": meta.get("raw_mno"), "norm": result.member_no}
                    )
                    continue
                if meta.get("already_scanned") or meta.get("grid_skipped"):
                    summary["skipped_already"] += 1
                    continue
                if not result.member_no:
                    summary["unmatched_stamps"].append({"page": page, "card": idx, "raw": result.model_dump()})
                    continue

                with db_session() as conn:
                    mno = _persist_payment_result(conn, page, idx, result, cost, roster)
                if not mno:
                    summary["unmatched_stamps"].append({"page": page, "card": idx, "raw": result.model_dump()})
                    continue
                if mno in already or mno in summary["scanned_this_batch"]:
                    summary["skipped_duplicate"] += 1
                else:
                    summary["scanned_this_batch"].append(mno)
                    already.add(mno)
                    new_count += 1
                page_members.append(mno)
            except Exception as exc:  # noqa: BLE001
                summary["failed_pages"].append({"page": page, "card": idx, "error": str(exc)})

        summary["pages_done"].append({"page": page, "cards": len(cards), "members": page_members})
        print(
            f"page {page}: cards={len(cards)} members={page_members} "
            f"batch={new_count}/{target_new} cost=${summary['cost_usd']:.4f}",
            flush=True,
        )

    summary["remaining_after"] = len(roster) - len(already & roster)
    summary["scanned_total"] = len(already)
    return summary
