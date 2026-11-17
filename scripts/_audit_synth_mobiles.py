import json
import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
roster = json.loads((ROOT / "server" / "roster" / "members-roster-2013.json").read_text(encoding="utf-8"))["members"]
synth = [m for m in roster if m.get("syntheticMobile")]
real = [m for m in roster if not m.get("syntheticMobile")]
print("roster", len(roster), "synthetic", len(synth), "real", len(real))
print("by source/type synth", Counter((m.get("source"), m.get("memberType")) for m in synth))
print("by source/type real", Counter((m.get("source"), m.get("memberType")) for m in real))
print("synth sample:")
for m in synth[:12]:
    excel = m.get("excel") or {}
    print(
        " ",
        m.get("gr"),
        m.get("name")[:45],
        m.get("mobile"),
        m.get("source"),
        m.get("memberType"),
        "excel_mobile=",
        excel.get("Mobile no.") or excel.get("Mobile") or excel.get("Phone") or "",
    )

c = sqlite3.connect(ROOT / "data" / "habsos.db")
print("db 6900 count", c.execute("select count(*) from customers where mobile like '6900%'").fetchone()[0])
print("db total", c.execute("select count(*) from customers").fetchone()[0])
print(
    "db sample",
    c.execute(
        "select member_code, name, mobile, govt_id_label from customers where mobile like '6900%' order by mobile limit 8"
    ).fetchall(),
)

# Compare two screenshot numbers
for mobile in ("6900000068", "6900000009"):
    row = c.execute(
        "select member_code, name, mobile, govt_id_label, notes from customers where mobile=?",
        (mobile,),
    ).fetchone()
    print("lookup", mobile, row)
    match = next((m for m in roster if m.get("mobile") == mobile), None)
    if match:
        print(" roster", match.get("name"), match.get("gr"), match.get("syntheticMobile"), match.get("excel"))
