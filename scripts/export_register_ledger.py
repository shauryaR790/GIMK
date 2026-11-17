"""Export register payment years from extractor DB into server/roster/register-ledger.json."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTRACTOR_DB = ROOT / "gymkhana-extractor" / "data" / "membership.db"
ROSTER = ROOT / "server" / "roster" / "members-roster-2013.json"
PENDING = ROOT / "server" / "roster" / "review-pending.json"
OUT = ROOT / "server" / "roster" / "register-ledger.json"

MONTHS = {
    1: "Jan",
    2: "Feb",
    3: "Mar",
    4: "Apr",
    5: "May",
    6: "Jun",
    7: "Jul",
    8: "Aug",
    9: "Sep",
    10: "Oct",
    11: "Nov",
    12: "Dec",
}


def norm_no(value: object) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    return digits.lstrip("0") or "0"


def main() -> None:
    roster = json.loads(ROSTER.read_text(encoding="utf-8"))
    roster_members = roster["members"] if isinstance(roster, dict) else roster
    by_gr = {}
    # Register M.No matches the main sheet (Sheet2). Sheet6 reuses Sr.Nos for life/corporate/institutional.
    for row in roster_members:
        gr = norm_no(row.get("gr"))
        if gr == "0":
            continue
        source = str(row.get("source") or "")
        existing = by_gr.get(gr)
        if not existing:
            by_gr[gr] = row
            continue
        existing_source = str(existing.get("source") or "")
        if existing_source == "Sheet6" and source != "Sheet6":
            by_gr[gr] = row
        elif existing_source != "Sheet2" and source == "Sheet2":
            by_gr[gr] = row

    pending = set()
    if PENDING.exists():
        payload = json.loads(PENDING.read_text(encoding="utf-8"))
        for no in payload.get("member_nos") or []:
            pending.add(norm_no(no))

    conn = sqlite3.connect(EXTRACTOR_DB)
    conn.row_factory = sqlite3.Row

    scans = {
        norm_no(r["member_no"]): dict(r)
        for r in conn.execute(
            "SELECT member_no, page_number, due_month, start_year_note, status, raw_json FROM payment_scans WHERE status='scanned'"
        )
    }

    member_rows = {
        norm_no(r["member_no"]): dict(r)
        for r in conn.execute(
            """
            SELECT member_no, full_name, due_month, membership_start_year, next_due_year, source_page, id
            FROM members
            WHERE member_no IS NOT NULL AND TRIM(member_no) != ''
            """
        )
    }

    payments_by_member: dict[str, list[dict]] = {}
    for r in conn.execute(
        """
        SELECT m.member_no, p.year, p.month, p.amount, p.paid, p.payment_date, p.notes
        FROM payments p
        JOIN members m ON m.id = p.member_id
        WHERE p.year IS NOT NULL
        ORDER BY m.member_no, p.year
        """
    ):
        key = norm_no(r["member_no"])
        payments_by_member.setdefault(key, []).append(dict(r))

    members_out = []
    all_nos = sorted(
        {norm_no(k) for k in by_gr} | set(scans) | set(member_rows) | pending,
        key=lambda x: int(x),
    )

    for gr in all_nos:
        if gr == "0" or gr not in by_gr:
            continue
        roster_row = by_gr[gr]
        scan = scans.get(gr)
        meta = member_rows.get(gr) or {}
        years = []
        if scan:
            raw = {}
            try:
                raw = json.loads(scan.get("raw_json") or "{}")
            except json.JSONDecodeError:
                raw = {}
            for entry in raw.get("payments") or []:
                year = entry.get("year")
                if not year:
                    continue
                amount = entry.get("amount")
                years.append(
                    {
                        "year": int(year),
                        "due_month": entry.get("due_month") or scan.get("due_month") or meta.get("due_month"),
                        "paid_month": None if not entry.get("paid") else entry.get("due_month") or scan.get("due_month"),
                        "amount": int(round(float(amount))) if amount not in (None, "") else None,
                        "paid": bool(entry.get("paid")),
                        "payment_date": entry.get("payment_date") or "",
                    }
                )
        if not years:
            for entry in payments_by_member.get(gr, []):
                years.append(
                    {
                        "year": int(entry["year"]),
                        "due_month": meta.get("due_month"),
                        "paid_month": entry.get("month") if entry.get("paid") else None,
                        "amount": int(round(float(entry["amount"]))) if entry.get("amount") not in (None, "") else None,
                        "paid": bool(entry.get("paid")),
                        "payment_date": entry.get("payment_date") or "",
                    }
                )

        years.sort(key=lambda row: row["year"])
        status = "scanned" if scan else ("review_pending" if gr in pending else "missing")
        due_month = scan.get("due_month") if scan else meta.get("due_month")
        members_out.append(
            {
                "member_no": str(gr).zfill(3),
                "gr": gr,
                "name": roster_row.get("name") or meta.get("full_name") or "",
                "mobile": "".join(ch for ch in str(roster_row.get("mobile") or "") if ch.isdigit()),
                "source": roster_row.get("source") or "",
                "member_type": roster_row.get("memberType") or "",
                "due_month": due_month,
                "due_month_label": MONTHS.get(int(due_month)) if due_month else "",
                "start_year": (scan.get("start_year_note") if scan else None) or meta.get("membership_start_year"),
                "next_due_year": meta.get("next_due_year"),
                "source_page": (scan.get("page_number") if scan else None) or meta.get("source_page"),
                "status": status,
                "years": years,
            }
        )

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(members_out),
        "scanned": sum(1 for m in members_out if m["status"] == "scanned"),
        "review_pending": sum(1 for m in members_out if m["status"] == "review_pending"),
        "members": members_out,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {OUT} · members={payload['count']} scanned={payload['scanned']} pending={payload['review_pending']}")


if __name__ == "__main__":
    main()
