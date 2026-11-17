"""Find PDF phones for Active Users (Sheet2) members that still have synthetic 6900… mobiles."""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROSTER = ROOT / "server" / "roster" / "members-roster-2013.json"
DB = ROOT / "gymkhana-extractor" / "data" / "membership.db"
POS = ROOT / "data" / "habsos.db"
OUT = ROOT / "gymkhana-extractor" / "output" / "logs" / "synth_phones_pdf_check.json"


def digits(value: object) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def norm_no(value: object) -> str:
    d = digits(value)
    return d.lstrip("0") or "0"


def normalize_mobile(value: object) -> str:
    raw = digits(value)
    if raw.startswith("91") and len(raw) == 12:
        raw = raw[2:]
    if len(raw) != 10:
        return ""
    if not raw.startswith(("6", "7", "8", "9")):
        return ""
    if raw.startswith("6900000"):
        return ""
    if raw.startswith(("20", "19")):
        return ""
    # date/year mush: x202y… or x201y…
    if re.match(r"^[6-9](?:20|19)\d{7}$", raw):
        return ""
    if "202" in raw[1:6] or "201" in raw[1:6] or "200" in raw[1:6]:
        return ""
    return raw


def prefer_mobile(values: list[tuple[str, str, int | None]]) -> tuple[str, str, int | None] | None:
    if not values:
        return None
    # Prefer numbers that look like Indian mobiles starting 9/8/7 (common in this roster)
    ranked = sorted(
        values,
        key=lambda item: (
            0 if item[0].startswith(("9", "8", "7")) else 1,
            0 if "extraction_results" in item[1] or "members" in item[1] else 1,
            item[0],
        ),
    )
    return ranked[0]


def main() -> None:
    roster = json.loads(ROSTER.read_text(encoding="utf-8"))["members"]
    # Active Users register = Sheet2. Sheet6 reuses Sr Nos and is not the PDF register sequence.
    synth = [
        m
        for m in roster
        if (m.get("syntheticMobile") or str(m.get("mobile") or "").startswith("6900000"))
        and str(m.get("source") or "") == "Sheet2"
        and norm_no(m.get("gr")) != "0"
    ]
    used_real = {
        digits(m.get("mobile"))
        for m in roster
        if digits(m.get("mobile")) and not str(m.get("mobile")).startswith("6900000")
    }

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row

    found = []
    scanned_no_phone = []
    not_scanned = []

    for row in sorted(synth, key=lambda m: int(norm_no(m.get("gr")))):
        gr = norm_no(row.get("gr"))
        mno = str(gr).zfill(3)
        member = conn.execute(
            """
            SELECT member_no, full_name, mobile, phone, landline, source_page
            FROM members WHERE CAST(member_no AS INTEGER) = ?
            ORDER BY updated_at DESC LIMIT 1
            """,
            (int(gr),),
        ).fetchone()
        scan = conn.execute(
            """
            SELECT page_number, raw_json
            FROM payment_scans
            WHERE CAST(member_no AS INTEGER) = ? AND status='scanned'
            ORDER BY id DESC LIMIT 1
            """,
            (int(gr),),
        ).fetchone()

        page = (scan["page_number"] if scan else None) or (member["source_page"] if member else None)
        candidates: list[tuple[str, str, int | None]] = []

        if member:
            for field in ("mobile", "phone"):
                mob = normalize_mobile(member[field])
                if mob:
                    candidates.append((mob, f"members.{field}", member["source_page"]))

        if page:
            for er in conn.execute(
                "SELECT raw_json FROM extraction_results WHERE page_number=? ORDER BY id DESC LIMIT 8",
                (page,),
            ):
                try:
                    payload = json.loads(er["raw_json"] or "{}")
                except json.JSONDecodeError:
                    continue
                for card in payload.get("members") or []:
                    if norm_no(card.get("member_no")) != gr:
                        continue
                    for field in ("mobile", "phone"):
                        mob = normalize_mobile(card.get(field))
                        if mob:
                            candidates.append((mob, f"extraction_results.{field}", page))

        # unique
        uniq: list[tuple[str, str, int | None]] = []
        seen = set()
        for item in candidates:
            if item[0] in seen:
                continue
            seen.add(item[0])
            uniq.append(item)

        best = prefer_mobile(uniq)
        item = {
            "gr": gr,
            "member_no": mno,
            "name": row.get("name"),
            "roster_mobile": row.get("mobile"),
            "member_type": row.get("memberType"),
            "page": page,
            "scanned": bool(scan),
            "candidates": [{"mobile": m, "from": s, "page": p} for m, s, p in uniq],
            "chosen": None if not best else {"mobile": best[0], "from": best[1], "page": best[2]},
            "chosen_conflict": bool(best and best[0] in used_real),
        }
        if best and best[0] not in used_real:
            found.append(item)
            used_real.add(best[0])
        elif best:
            item["skip_reason"] = "pdf_mobile_already_used_by_another_member"
            scanned_no_phone.append(item)
        elif scan or member:
            scanned_no_phone.append(item)
        else:
            not_scanned.append(item)

    payload = {
        "sheet2_synth": len(synth),
        "found_usable": len(found),
        "scanned_but_no_usable_phone": len(scanned_no_phone),
        "not_scanned": len(not_scanned),
        "found": found,
        "scanned_no_phone": scanned_no_phone,
        "not_scanned": not_scanned,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"Sheet2 synth={len(synth)} found_usable={len(found)} "
        f"scanned_no_usable={len(scanned_no_phone)} not_scanned={len(not_scanned)}"
    )
    for row in found[:30]:
        ch = row["chosen"]
        print(f"  {row['member_no']} {row['name'][:42]:42} -> {ch['mobile']}  page {ch['page']} ({ch['from']})")
    if len(found) > 30:
        print(f"  ... +{len(found)-30} more")
    print("wrote", OUT)


def apply_found() -> None:
    payload = json.loads(OUT.read_text(encoding="utf-8"))
    found = payload.get("found") or []
    if not found:
        print("nothing to apply")
        return
    roster_data = json.loads(ROSTER.read_text(encoding="utf-8"))
    members = roster_data["members"]
    by_key = {
        (str(m.get("source") or ""), norm_no(m.get("gr")), str(m.get("name") or "").strip()): m
        for m in members
    }
    pos = sqlite3.connect(POS)
    updated_roster = 0
    updated_pos = 0
    for row in found:
        chosen = row.get("chosen") or {}
        mobile = chosen.get("mobile")
        if not mobile:
            continue
        key = ("Sheet2", row["gr"], str(row["name"]).strip())
        member = by_key.get(key)
        if not member:
            continue
        old = digits(member.get("mobile"))
        member["mobile"] = mobile
        member["syntheticMobile"] = False
        notes = str(member.get("notes") or "")
        notes = notes.replace("Phone missing in roster · ", "").replace("Phone missing in roster", "")
        if f"Mobile no.={old}" in notes:
            notes = notes.replace(f"Mobile no.={old}", f"Mobile no.={mobile}")
        elif "Mobile no.=" not in notes:
            notes = (notes + f" · Mobile no.={mobile}").strip(" ·")
        member["notes"] = notes
        updated_roster += 1
        cur = pos.execute(
            "UPDATE customers SET mobile = ?, notes = REPLACE(REPLACE(IFNULL(notes,''), 'Phone missing in roster · ', ''), 'Phone missing in roster', '') WHERE mobile = ? AND name = ?",
            (mobile, old, row["name"]),
        )
        updated_pos += cur.rowcount
    roster_data["members"] = members
    ROSTER.write_text(json.dumps(roster_data, ensure_ascii=False, indent=2), encoding="utf-8")
    pos.commit()
    print(f"applied roster={updated_roster} pos={updated_pos}")


if __name__ == "__main__":
    import sys

    main()
    if "--apply" in sys.argv:
        apply_found()
