import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
db = sqlite3.connect(ROOT / "data" / "habsos.db")
roster = json.loads((ROOT / "server" / "roster" / "members-roster-2013.json").read_text(encoding="utf-8"))
members = roster["members"]

for name in ("Gumansingh V. Waghela", "A.B.Chudasma"):
    row = next(m for m in members if m["name"] == name)
    print("roster", name, "gr", row.get("gr"), "mobile", row.get("mobile"), "type", row.get("memberType"))
    cust = db.execute(
        "select id, name, mobile, govt_id_label, tags from customers where name=?",
        (name,),
    ).fetchone()
    print("cust", cust)
    gr = str(row.get("gr") or "").lstrip("0") or "0"
    meta = db.execute(
        "select * from member_register_meta where member_no=? or customer_id=?",
        (str(gr).zfill(3), cust[0] if cust else ""),
    ).fetchall()
    print("meta", meta)
    label = f"Roster Gr.{gr}"
    by_label = db.execute(
        "select id, name, govt_id_label from customers where govt_id_label=?",
        (label,),
    ).fetchall()
    print("by label", label, by_label)

# how many ledger grs failed to link?
ledger = json.loads((ROOT / "server" / "roster" / "register-ledger.json").read_text(encoding="utf-8"))
missing = []
for row in ledger["members"]:
    gr = str(row["gr"]).lstrip("0") or "0"
    hit = db.execute(
        "select id from customers where govt_id_label=?",
        (f"Roster Gr.{gr}",),
    ).fetchone()
    if not hit:
        missing.append((gr, row.get("name"), row.get("status")))
print("ledger missing links", len(missing), "sample", missing[:10])
print(
    "customers with Roster Gr.",
    db.execute("select count(*) from customers where govt_id_label like 'Roster Gr.%'").fetchone()[0],
)
print(
    "customers roster other",
    db.execute(
        "select govt_id_label, count(*) from customers where govt_id_label like 'Roster%' group by govt_id_label having govt_id_label not like 'Roster Gr.%' limit 20"
    ).fetchall(),
)
