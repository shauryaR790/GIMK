"""For synth members: save sticky mobile as alt phone when it's already used; note landlines."""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROSTER = ROOT.parent / "server" / "roster" / "members-roster-2013.json"
POS_DB = ROOT.parent / "data" / "habsos.db"
OCR = ROOT / "output" / "logs" / "synth_sticky_ocr.json"


def digits(value: object) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def norm_no(value: object) -> str:
    d = digits(value)
    return d.lstrip("0") or "0"


def gr_ok(gr: str, text: str) -> bool:
    return bool(re.search(rf"(?<!\d)0*{re.escape(str(gr))}(?!\d)", (text or "").replace(" ", "")))


def main() -> None:
    payload = json.loads(OCR.read_text(encoding="utf-8"))
    roster_data = json.loads(ROSTER.read_text(encoding="utf-8"))
    members = roster_data["members"] if isinstance(roster_data, dict) else roster_data
    by_key = {
        ("Sheet2", norm_no(m.get("gr")), str(m.get("name") or "").strip()): m
        for m in members
        if m.get("source") == "Sheet2"
    }
    pos = sqlite3.connect(POS_DB)
    alt_n = land_n = 0
    for row in payload.get("results") or []:
        if not gr_ok(str(row.get("gr")), row.get("ocr_text") or ""):
            continue
        member = by_key.get(("Sheet2", str(row["gr"]), str(row["name"]).strip()))
        if not member:
            continue
        mobiles = row.get("mobiles") or []
        lands = re.findall(r"(?<!\d)(232\d{5})(?!\d)", re.sub(r"\s+", "", row.get("ocr_text") or ""))
        # alt mobile from sticky if primary is still synthetic
        if mobiles and (member.get("syntheticMobile") or str(member.get("mobile") or "").startswith("6900000")):
            alt = mobiles[0]
            if not digits(member.get("mobileAlt") or ""):
                member["mobileAlt"] = alt
            notes = str(member.get("notes") or "")
            if f"Register mobile={alt}" not in notes:
                member["notes"] = (notes + f" · Register mobile={alt} (also on another member)").strip(" ·")
            # POS: emergency_contact is alt phone
            old = digits(member.get("mobile"))
            cur = pos.execute(
                "UPDATE customers SET emergency_contact = CASE WHEN IFNULL(emergency_contact,'')='' THEN ? ELSE emergency_contact END, notes=? WHERE mobile=? AND name=?",
                (alt, member["notes"], old, row["name"]),
            )
            alt_n += cur.rowcount
            print(f"ALT {row['member_no']} {row['name'][:35]} alt={alt}")
        elif lands and (member.get("syntheticMobile") or str(member.get("mobile") or "").startswith("6900000")):
            land = lands[0]
            notes = str(member.get("notes") or "")
            if f"Register landline={land}" not in notes:
                member["notes"] = (notes + f" · Register landline={land}").strip(" ·")
            old = digits(member.get("mobile"))
            cur = pos.execute(
                "UPDATE customers SET notes=? WHERE mobile=? AND name=?",
                (member["notes"], old, row["name"]),
            )
            land_n += cur.rowcount
            print(f"LAND {row['member_no']} {row['name'][:35]} landline={land}")

    if isinstance(roster_data, dict):
        roster_data["members"] = members
        ROSTER.write_text(json.dumps(roster_data, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        ROSTER.write_text(json.dumps(members, ensure_ascii=False, indent=2), encoding="utf-8")
    pos.commit()
    print(f"done alt_updates={alt_n} landline_notes={land_n}")


if __name__ == "__main__":
    main()
