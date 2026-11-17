import sqlite3
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
roster = json.loads((ROOT.parent / "server" / "roster" / "members-roster-2013.json").read_text(encoding="utf-8"))
members = roster["members"] if isinstance(roster, dict) else roster

def pad(gr):
    digits = "".join(ch for ch in str(gr) if ch.isdigit())
    if not digits:
        return None
    return digits.zfill(3) if len(digits) <= 3 else digits

roster_nos = []
for m in members:
    n = pad(m.get("gr"))
    if n:
        roster_nos.append((n, (m.get("name") or "").strip()))

c = sqlite3.connect(ROOT / "data" / "membership.db")
scanned = {
    str(r[0])
    for r in c.execute("select distinct member_no from payment_scans where status='scanned'")
}
missing = [(n, name) for n, name in roster_nos if n not in scanned]
print(f"scanned={len(scanned)} missing={len(missing)}")
print("first 40 missing:")
for n, name in missing[:40]:
    print(f"  {n}  {name}")
