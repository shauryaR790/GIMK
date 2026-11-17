"""Export the unscanned roster members (~249) to a printable PDF."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fpdf import FPDF

ROOT = Path(__file__).resolve().parents[1]
ROSTER = ROOT.parent / "server" / "roster" / "members-roster-2013.json"
DB = ROOT / "data" / "membership.db"
OUT = ROOT / "output" / "exports" / "missing_members_249.pdf"


def pad(gr) -> str | None:
    digits = "".join(ch for ch in str(gr or "") if ch.isdigit())
    if not digits:
        return None
    return digits.zfill(3) if len(digits) <= 3 else digits


def main() -> int:
    data = json.loads(ROSTER.read_text(encoding="utf-8"))
    members = data["members"] if isinstance(data, dict) else data
    c = sqlite3.connect(DB)
    scanned = {
        str(r[0])
        for r in c.execute("select distinct member_no from payment_scans where status='scanned'")
    }

    missing = []
    for m in members:
        no = pad(m.get("gr"))
        if not no or no in scanned:
            continue
        missing.append(
            {
                "member_no": no,
                "name": (m.get("name") or "").strip() or "—",
                "mobile": (m.get("mobile") or "").strip() or "—",
                "address": (m.get("address") or "").strip().replace("\n", " ") or "—",
            }
        )
    missing.sort(key=lambda x: int("".join(ch for ch in x["member_no"] if ch.isdigit()) or 0))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 8, "Gandhinagar Gymkhana - Missing payment scans", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(
        0,
        6,
        f"Total missing from Active Users roster: {len(missing)} / 1627",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.cell(
        0,
        6,
        "These M.Nos were not found/scanned in the register extract yet.",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(4)

    # header
    pdf.set_font("Helvetica", "B", 9)
    col = [18, 70, 32, 70]
    headers = ["M.No", "Name", "Mobile", "Address"]
    for w, h in zip(col, headers):
        pdf.cell(w, 7, h, border=1)
    pdf.ln()

    pdf.set_font("Helvetica", "", 8)
    for i, m in enumerate(missing, 1):
        # simple row; truncate long fields for fpdf latin-1 safety
        def clean(s: str, n: int) -> str:
            s = s.encode("latin-1", "replace").decode("latin-1")
            return (s[: n - 1] + "...") if len(s) > n else s

        vals = [
            m["member_no"],
            clean(m["name"], 42),
            clean(m["mobile"], 18),
            clean(m["address"], 48),
        ]
        # page break if near bottom
        if pdf.get_y() > 275:
            pdf.add_page()
            pdf.set_font("Helvetica", "B", 9)
            for w, h in zip(col, headers):
                pdf.cell(w, 7, h, border=1)
            pdf.ln()
            pdf.set_font("Helvetica", "", 8)
        for w, v in zip(col, vals):
            pdf.cell(w, 6, v, border=1)
        pdf.ln()

    pdf.ln(6)
    pdf.set_font("Helvetica", "I", 8)
    pdf.multi_cell(
        0,
        5,
        f"Generated from Active Users roster vs payment_scans. Count={len(missing)}. "
        "Not register page images - member list of unscanned IDs.",
    )
    pdf.output(str(OUT))
    print(str(OUT))
    print(f"count={len(missing)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
