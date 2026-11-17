"""Mark unscanned roster members as review_pending in membership.db."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROSTER = ROOT.parent / "server" / "roster" / "members-roster-2013.json"
DB = ROOT / "data" / "membership.db"
OUT = ROOT.parent / "server" / "roster" / "review-pending.json"


def pad(gr) -> str | None:
    digits = "".join(ch for ch in str(gr or "") if ch.isdigit())
    if not digits:
        return None
    return digits.zfill(3) if len(digits) <= 3 else digits


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def main() -> int:
    data = json.loads(ROSTER.read_text(encoding="utf-8"))
    members = data["members"] if isinstance(data, dict) else data
    c = sqlite3.connect(DB)
    scanned = {
        str(r[0])
        for r in c.execute("select distinct member_no from payment_scans where status='scanned'")
    }
    pending = []
    for m in members:
        no = pad(m.get("gr"))
        if not no or no in scanned:
            continue
        name = (m.get("name") or "").strip() or None
        mobile = (m.get("mobile") or "").strip() or None
        addr = (m.get("address") or "").strip() or None
        pending.append({"member_no": no, "name": name, "mobile": mobile, "address": addr})
        row = c.execute("SELECT id, notes FROM members WHERE member_no=?", (no,)).fetchone()
        note = "review_pending"
        if row:
            c.execute(
                """
                UPDATE members SET
                  full_name=COALESCE(?, full_name),
                  mobile=COALESCE(?, mobile),
                  phone=COALESCE(?, phone),
                  address=COALESCE(?, address),
                  notes=?,
                  verified=0,
                  confidence=0,
                  updated_at=?
                WHERE id=?
                """,
                (name, mobile, mobile, addr, note, now(), row[0]),
            )
        else:
            c.execute(
                """
                INSERT INTO members (
                  member_no, full_name, address, landline, mobile, phone,
                  membership_start_month, membership_start_year, due_month, next_due_year,
                  notes, source_page, confidence, verified, created_at, updated_at
                ) VALUES (?, ?, ?, NULL, ?, ?, NULL, NULL, NULL, NULL, ?, NULL, 0, 0, ?, ?)
                """,
                (no, name, addr, mobile, mobile, note, now(), now()),
            )
    c.commit()
    OUT.write_text(
        json.dumps({"count": len(pending), "member_nos": [p["member_no"] for p in pending], "members": pending}, indent=2),
        encoding="utf-8",
    )
    print(f"marked={len(pending)} wrote={OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
