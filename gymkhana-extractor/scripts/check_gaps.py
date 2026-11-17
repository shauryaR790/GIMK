import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.db import connect

conn = connect()
rows = conn.execute(
    """
    SELECT member_no, full_name, source_page
    FROM members
    ORDER BY CAST(member_no AS INTEGER), member_no
    """
).fetchall()
nums = []
for r in rows:
    digits = "".join(ch for ch in str(r["member_no"] or "") if ch.isdigit())
    if digits:
        nums.append((int(digits), r["member_no"], r["full_name"], r["source_page"]))

print("members", len(nums))
print("min", nums[0][0] if nums else None, "max", nums[-1][0] if nums else None)
print("first30", [n[1] for n in nums[:30]])

# gaps in first 100 range
present = {n[0] for n in nums}
low = [i for i in range(1, 101) if i in present]
missing_1_100 = [i for i in range(1, 101) if i not in present]
print("present_1_100", low)
print("missing_1_100_count", len(missing_1_100))
print("missing_1_50", [i for i in missing_1_100 if i <= 50])

# pages extracted vs member_nos
pages = conn.execute(
    """
    SELECT page_number, extract_status
    FROM source_pages
    WHERE extract_status='done'
    ORDER BY page_number
    """
).fetchall()
print("extracted_pages", len(pages), "range", pages[0]["page_number"] if pages else None, "-", pages[-1]["page_number"] if pages else None)

# raw extractions: page -> member_no for first 40 pages
raw = conn.execute(
    """
    SELECT page_number, raw_json
    FROM extraction_results
    WHERE page_number <= 40
    ORDER BY page_number, id DESC
    """
).fetchall()
import json
seen_pages = set()
print("--- page -> extracted member_no (1-40) ---")
for r in raw:
    if r["page_number"] in seen_pages:
        continue
    seen_pages.add(r["page_number"])
    d = json.loads(r["raw_json"])
    print(f"p{r['page_number']:03d} -> {d.get('member_no')!r} {d.get('full_name')!r}")

# even vs odd among low numbers
evens = [n for n in nums if n[0] <= 100 and n[0] % 2 == 0]
odds = [n for n in nums if n[0] <= 100 and n[0] % 2 == 1]
print("odds_1_100", len(odds), "evens_1_100", len(evens))
print("sample_evens", [n[1] for n in evens[:20]])
conn.close()
