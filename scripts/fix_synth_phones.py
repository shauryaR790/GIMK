"""Replace recoverable synthetic 6900… phones with Excel mobiles; mark the rest clearly."""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROSTER = ROOT / "server" / "roster" / "members-roster-2013.json"
DB = ROOT / "data" / "habsos.db"


def digits(value: object) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def excel_phone(excel: dict) -> str:
    for key in ("Mobile no.", "Mobile", "Phone", "Mobile No", "mobile"):
        raw = digits(excel.get(key))
        if raw:
            if raw.startswith("91") and len(raw) == 12:
                raw = raw[2:]
            return raw
    line = str(excel.get("Line") or "")
    hits = re.findall(r"(?<!\d)(?:\+91[-\s]?)?([6-9]\d{9})(?!\d)", line)
    return hits[-1] if hits else ""


def main() -> None:
    data = json.loads(ROSTER.read_text(encoding="utf-8"))
    members = data["members"] if isinstance(data, dict) else data

    used = {digits(m.get("mobile")) for m in members if digits(m.get("mobile")) and not str(m.get("mobile")).startswith("6900000")}
    repaired = []
    still_missing = []

    for m in members:
        mobile = digits(m.get("mobile"))
        if not (m.get("syntheticMobile") or mobile.startswith("6900000")):
            continue
        candidate = excel_phone(m.get("excel") or {})
        if candidate and len(candidate) == 10 and candidate.startswith(("6", "7", "8", "9")) and candidate not in used:
            old = mobile
            m["mobile"] = candidate
            m["syntheticMobile"] = False
            # refresh notes snippet if present
            notes = str(m.get("notes") or "")
            notes = notes.replace("Phone missing in roster · ", "").replace("Phone missing in roster", "")
            if f"Mobile no.={old}" in notes:
                notes = notes.replace(f"Mobile no.={old}", f"Mobile no.={candidate}")
            elif "Mobile no.=" not in notes and candidate:
                notes = (notes + f" · Mobile no.={candidate}").strip(" ·")
            m["notes"] = notes
            used.add(candidate)
            repaired.append((m.get("gr"), m.get("name"), old, candidate))
        else:
            still_missing.append((m.get("gr"), m.get("name"), mobile, candidate or ""))

    if isinstance(data, dict):
        data["members"] = members
        ROSTER.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        ROSTER.write_text(json.dumps(members, ensure_ascii=False, indent=2), encoding="utf-8")

    conn = sqlite3.connect(DB)
    updated = 0
    for gr, name, old, new in repaired:
        cur = conn.execute(
            "UPDATE customers SET mobile = ?, notes = REPLACE(REPLACE(notes, 'Phone missing in roster · ', ''), 'Phone missing in roster', '') WHERE mobile = ? AND name = ?",
            (new, old, name),
        )
        updated += cur.rowcount
    conn.commit()
    print(f"roster repaired={len(repaired)} still_missing={len(still_missing)} db_updated={updated}")
    for row in repaired[:20]:
        print(" fixed", row)
    if len(repaired) > 20:
        print(" ...")
    print("still missing sample", still_missing[:8])


if __name__ == "__main__":
    main()
