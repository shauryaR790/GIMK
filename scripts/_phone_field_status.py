import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
c = sqlite3.connect(ROOT / "gymkhana-extractor" / "data" / "membership.db")
c.row_factory = sqlite3.Row
rows = c.execute(
    """
    SELECT page_number, card_index, transcribed_value, corrected_value, exact_visible_text,
           is_blank, is_unreadable, ink_ratio, confidence, crop_path
    FROM field_extractions
    WHERE field_type='phone'
    ORDER BY page_number, card_index
    """
).fetchall()
print("phone crops", len(rows))
filled = [dict(r) for r in rows if (r["transcribed_value"] or r["corrected_value"] or r["exact_visible_text"]) and not r["is_blank"]]
print("with text", len(filled))
for r in filled[:20]:
    print(r["page_number"], r["card_index"], r["transcribed_value"] or r["corrected_value"] or r["exact_visible_text"], "blank", r["is_blank"], "ink", round(r["ink_ratio"] or 0, 3))

# how many sheet2 synth have payment_scans pages
roster = json.loads((ROOT / "server" / "roster" / "members-roster-2013.json").read_text(encoding="utf-8"))["members"]
synth = [
    m for m in roster
    if (m.get("syntheticMobile") or str(m.get("mobile") or "").startswith("6900000"))
    and m.get("source") == "Sheet2"
]
print("sheet2 synth remaining", len(synth))
pages = []
for m in synth:
    gr = "".join(ch for ch in str(m.get("gr") or "") if ch.isdigit()).lstrip("0") or "0"
    if gr == "0":
        continue
    scan = c.execute(
        "select page_number, card_index from payment_scans where cast(member_no as integer)=? and status='scanned' order by id desc limit 1",
        (int(gr),),
    ).fetchone()
    if scan:
        pages.append((gr, m["name"], scan["page_number"], scan["card_index"]))
print("with scan page", len(pages), "unique pages", len({p[2] for p in pages}))
print("sample", pages[:10])
