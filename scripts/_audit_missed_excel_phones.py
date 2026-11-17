import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
roster = json.loads((ROOT / "server" / "roster" / "members-roster-2013.json").read_text(encoding="utf-8"))["members"]


def digits(value: object) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


missed = []
for m in roster:
    excel = m.get("excel") or {}
    excel_phone = ""
    for key in ("Mobile no.", "Mobile", "Phone", "Mobile No", "mobile"):
        if excel.get(key):
            excel_phone = digits(excel.get(key))
            break
    # also search line text for a 10-digit Indian mobile
    if not excel_phone:
        line = str(excel.get("Line") or "")
        hit = re.findall(r"(?<!\d)(?:\+91[-\s]?)?([6-9]\d{9})(?!\d)", line)
        if hit:
            excel_phone = hit[-1]
    if m.get("syntheticMobile") and excel_phone and not excel_phone.startswith("6900000"):
        missed.append((m.get("gr"), m.get("name"), m.get("mobile"), excel_phone, m.get("source")))

print("synthetic with real excel phone", len(missed))
for row in missed[:30]:
    print(row)

# how many excel rows had Mobile no. key present vs empty among synth
empty = 0
present_empty = 0
present_value = 0
for m in roster:
    if not m.get("syntheticMobile"):
        continue
    excel = m.get("excel") or {}
    if "Mobile no." in excel or "Mobile" in excel:
        val = digits(excel.get("Mobile no.") or excel.get("Mobile") or "")
        if val:
            present_value += 1
        else:
            present_empty += 1
    else:
        empty += 1
print("synth excel mobile key missing", empty, "present empty", present_empty, "present value", present_value)

# sample of real phones in excel for Sheet2
has_phone = 0
no_phone = 0
for m in roster:
    if m.get("source") != "Sheet2":
        continue
    excel = m.get("excel") or {}
    val = digits(excel.get("Mobile no.") or "")
    if val:
        has_phone += 1
    else:
        no_phone += 1
print("Sheet2 excel Mobile no. filled", has_phone, "blank", no_phone)
