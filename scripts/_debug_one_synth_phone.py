import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
roster = json.loads((ROOT / "server" / "roster" / "members-roster-2013.json").read_text(encoding="utf-8"))["members"]
conn = sqlite3.connect(ROOT / "gymkhana-extractor" / "data" / "membership.db")
conn.row_factory = sqlite3.Row

# inspect a few synth Sheet2
targets = ["22", "39", "50", "6", "113"]
for gr in targets:
    row = next(m for m in roster if str(m.get("gr")) == gr and m.get("source") == "Sheet2")
    print("\n===", gr, row["name"], "synth", row.get("syntheticMobile"), "mobile", row.get("mobile"))
    m = conn.execute(
        "select member_no,full_name,mobile,phone,source_page from members where cast(member_no as integer)=?",
        (int(gr),),
    ).fetchone()
    print(" members", dict(m) if m else None)
    scan = conn.execute(
        "select page_number from payment_scans where cast(member_no as integer)=? and status='scanned'",
        (int(gr),),
    ).fetchone()
    print(" scan page", None if not scan else scan["page_number"])
    page = (scan["page_number"] if scan else None) or (m["source_page"] if m else None)
    if page:
        for er in conn.execute(
            "select raw_json from extraction_results where page_number=? order by id desc limit 3",
            (page,),
        ):
            payload = json.loads(er["raw_json"])
            for card in payload.get("members") or []:
                if str(int("".join(ch for ch in str(card.get("member_no") or "") if ch.isdigit()) or 0)) == str(int(gr)):
                    print(" extract card", {k: card.get(k) for k in ("member_no", "full_name", "mobile", "phone", "landline")})
    # is extracted mobile owned elsewhere?
    if m and m["mobile"]:
        owners = [x for x in roster if x.get("mobile") == m["mobile"]]
        print(" owners of members.mobile", [(o.get("gr"), o.get("name"), o.get("source"), o.get("syntheticMobile")) for o in owners])
