"""Re-parse sticky OCR results; apply mobiles only when sticky text matches M.No."""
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


def normalize_mobile(value: object) -> str:
    raw = digits(value)
    if raw.startswith("91") and len(raw) == 12:
        raw = raw[2:]
    if len(raw) != 10 or not raw.startswith(("6", "7", "8", "9")):
        return ""
    if raw.startswith("6900000"):
        return ""
    if re.match(r"^[6-9](?:20|19)\d{7}$", raw):
        return ""
    if "202" in raw[1:6] or "201" in raw[1:6]:
        return ""
    if len(set(raw)) <= 3:
        return ""
    return raw


def mobiles_in(text: str) -> list[str]:
    found = []
    for hit in re.findall(r"(?<!\d)([6-9]\d{9})(?!\d)", re.sub(r"\s+", "", text or "")):
        mob = normalize_mobile(hit)
        if mob and mob not in found:
            found.append(mob)
    return found


def gr_in_text(gr: str, text: str) -> bool:
    return bool(re.search(rf"(?<!\d)0*{re.escape(str(gr))}(?!\d)", (text or "").replace(" ", "")))


def main() -> None:
    payload = json.loads(OCR.read_text(encoding="utf-8"))
    roster_data = json.loads(ROSTER.read_text(encoding="utf-8"))
    members = roster_data["members"] if isinstance(roster_data, dict) else roster_data
    used = {
        digits(m.get("mobile"))
        for m in members
        if digits(m.get("mobile")) and not str(m.get("mobile")).startswith("6900000")
    }

    recover = []
    landline_only = []
    no_mobile = []
    for row in payload.get("results") or []:
        if row.get("status") == "no_page":
            continue
        gr = str(row.get("gr") or "")
        text = row.get("ocr_text") or ""
        if not gr_in_text(gr, text):
            continue
        mobiles = mobiles_in(text)
        usable = [m for m in mobiles if m not in used]
        usable.sort(key=lambda n: (0 if n.startswith("9") else 1, n))
        if usable:
            recover.append({**row, "chosen_mobile": usable[0], "all_mobiles": mobiles})
            used.add(usable[0])
        elif re.search(r"(?<!\d)232\d{5}(?!\d)", re.sub(r"\s+", "", text)):
            landline_only.append(row)
        else:
            no_mobile.append(row)

    print(f"recoverable_mobiles={len(recover)} matched_landline_only={len(landline_only)} matched_no_mobile={len(no_mobile)}")
    for row in recover:
        print(f"  {row['member_no']} {str(row['name'])[:40]} -> {row['chosen_mobile']}")

    by_key = {
        ("Sheet2", norm_no(m.get("gr")), str(m.get("name") or "").strip()): m
        for m in members
        if m.get("source") == "Sheet2"
    }
    pos = sqlite3.connect(POS_DB)
    n_roster = n_pos = 0
    for row in recover:
        member = by_key.get(("Sheet2", str(row["gr"]), str(row["name"]).strip()))
        if not member:
            continue
        if not (member.get("syntheticMobile") or str(member.get("mobile") or "").startswith("6900000")):
            continue
        old = digits(member.get("mobile"))
        mobile = row["chosen_mobile"]
        member["mobile"] = mobile
        member["syntheticMobile"] = False
        notes = str(member.get("notes") or "")
        notes = notes.replace("Phone missing in roster · ", "").replace("Phone missing in roster", "")
        notes = (notes + f" · Mobile no.={mobile} (from register sticky)").strip(" ·")
        member["notes"] = notes
        n_roster += 1
        n_pos += pos.execute(
            "UPDATE customers SET mobile=?, notes=REPLACE(REPLACE(IFNULL(notes,''),'Phone missing in roster · ',''),'Phone missing in roster','') WHERE mobile=? AND name=?",
            (mobile, old, row["name"]),
        ).rowcount
    if isinstance(roster_data, dict):
        roster_data["members"] = members
        ROSTER.write_text(json.dumps(roster_data, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        ROSTER.write_text(json.dumps(members, ensure_ascii=False, indent=2), encoding="utf-8")
    pos.commit()

    still = sum(1 for m in members if m.get("source") == "Sheet2" and (m.get("syntheticMobile") or str(m.get("mobile") or "").startswith("6900000")))
    print(f"applied roster={n_roster} pos={n_pos}")
    print(f"sheet2 still synthetic/missing mobile={still}")
    summary = {
        "recovered": recover,
        "matched_landline_only_count": len(landline_only),
        "matched_no_mobile_count": len(no_mobile),
        "sheet2_still_synthetic": still,
    }
    (ROOT / "output" / "logs" / "synth_sticky_apply.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
