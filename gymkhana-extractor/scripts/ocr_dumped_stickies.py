"""OCR already-dumped sticky crops with RapidOCR; apply mobiles when confident."""
from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path

from rapidocr_onnxruntime import RapidOCR

ROOT = Path(__file__).resolve().parents[1]
ROSTER = ROOT.parent / "server" / "roster" / "members-roster-2013.json"
POS_DB = ROOT.parent / "data" / "habsos.db"
DUMP = ROOT / "output" / "logs" / "synth_sticky_dump.json"
OUT = ROOT / "output" / "logs" / "synth_sticky_ocr.json"
APPLY = "--apply" in sys.argv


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
    if re.match(r"^[6-9](?:20|19)\d{7}$", raw):
        return ""
    if "202" in raw[1:6] or "201" in raw[1:6] or "200" in raw[1:6]:
        return ""
    if len(set(raw)) <= 3:
        return ""
    return raw


def extract_mobiles(text: str) -> list[str]:
    found = []
    for line in text.splitlines():
        compact = re.sub(r"[^\d]", "", line)
        if len(compact) == 10:
            mob = normalize_mobile(compact)
            if mob and mob not in found:
                found.append(mob)
    for hit in re.findall(r"(?<!\d)([6-9]\d{9})(?!\d)", re.sub(r"\s+", "", text)):
        mob = normalize_mobile(hit)
        if mob and mob not in found:
            found.append(mob)
    return found


def extract_landlines(text: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"(?<!\d)(232\d{5})(?!\d)", re.sub(r"\s+", "", text))))


def main() -> None:
    dump = json.loads(DUMP.read_text(encoding="utf-8"))
    roster_data = json.loads(ROSTER.read_text(encoding="utf-8"))
    roster = roster_data["members"] if isinstance(roster_data, dict) else roster_data
    used = {
        digits(m.get("mobile"))
        for m in roster
        if digits(m.get("mobile")) and not str(m.get("mobile")).startswith("6900000")
    }
    ocr = RapidOCR()

    found = []
    landline_only = []
    blank = []
    no_page = []
    no_sticky = []
    results = []

    for row in dump.get("rows") or []:
        item = {
            "gr": row.get("gr"),
            "member_no": row.get("member_no"),
            "name": row.get("name"),
            "page": row.get("page"),
            "status": row.get("status"),
        }
        if row.get("status") == "no_page":
            no_page.append(item)
            results.append(item)
            continue
        stickies = row.get("stickies") or []
        if not stickies:
            item["status"] = "no_sticky"
            no_sticky.append(item)
            results.append(item)
            continue

        best = None
        for sticky in stickies:
            path = sticky.get("path")
            if not path or not Path(path).exists():
                continue
            result, _ = ocr(path)
            text = "\n".join(line[1] for line in (result or []) if len(line) > 1)
            score = 0
            gr = str(row.get("gr") or "")
            if re.search(rf"(?<!\d)0*{re.escape(gr)}(?!\d)", text.replace(" ", "")):
                score += 5
            for bit in [p for p in re.split(r"[^A-Za-z]+", str(row.get("name") or "")) if len(p) >= 3][:3]:
                if bit.lower() in text.lower():
                    score += 2
            mobiles = extract_mobiles(text)
            lands = extract_landlines(text)
            score += 3 if mobiles else 0
            score += 1 if lands else 0
            cand = {"path": path, "text": text, "mobiles": mobiles, "lands": lands, "score": score}
            if best is None or cand["score"] > best["score"]:
                best = cand

        if not best:
            item["status"] = "ocr_failed"
            results.append(item)
            continue

        item.update(
            {
                "crop": best["path"],
                "ocr_text": best["text"][:500],
                "mobiles": best["mobiles"],
                "landlines": best["lands"],
                "match_score": best["score"],
            }
        )
        usable = [m for m in best["mobiles"] if m not in used]
        usable.sort(key=lambda n: (0 if n.startswith("9") else 1, n))
        if usable and best["score"] >= 2:
            item["status"] = "mobile_found"
            item["chosen_mobile"] = usable[0]
            used.add(usable[0])
            found.append(item)
            print(f"MOBILE {item['member_no']} {str(item['name'])[:35]} -> {usable[0]}", flush=True)
        elif best["lands"]:
            item["status"] = "landline_only"
            item["chosen_landline"] = best["lands"][0]
            landline_only.append(item)
            print(f"LANDLINE {item['member_no']} {str(item['name'])[:35]} -> {best['lands'][0]}", flush=True)
        else:
            item["status"] = "no_phone_on_sticky"
            blank.append(item)
            print(f"NONE {item['member_no']} {str(item['name'])[:35]} text={best['text'][:80]!r}", flush=True)
        results.append(item)

    payload = {
        "total": len(results),
        "mobile_found": len(found),
        "landline_only": len(landline_only),
        "no_phone_on_sticky": len(blank),
        "no_sticky": len(no_sticky),
        "no_page": len(no_page),
        "found": found,
        "landline_only_rows": landline_only,
        "blank_rows": blank,
        "no_page_rows": no_page,
        "results": results,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"done mobile_found={len(found)} landline_only={len(landline_only)} "
        f"blank={len(blank)} no_sticky={len(no_sticky)} no_page={len(no_page)}"
    )

    if APPLY and found:
        by_key = {
            ("Sheet2", norm_no(m.get("gr")), str(m.get("name") or "").strip()): m
            for m in roster
            if m.get("source") == "Sheet2"
        }
        pos = sqlite3.connect(POS_DB)
        n_roster = n_pos = 0
        for row in found:
            member = by_key.get(("Sheet2", str(row["gr"]), str(row["name"]).strip()))
            if not member:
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
            roster_data["members"] = roster
            ROSTER.write_text(json.dumps(roster_data, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            ROSTER.write_text(json.dumps(roster, ensure_ascii=False, indent=2), encoding="utf-8")
        pos.commit()
        print(f"applied roster={n_roster} pos={n_pos}")
    elif found:
        print("pass --apply to write mobiles into Active Users")


if __name__ == "__main__":
    main()
