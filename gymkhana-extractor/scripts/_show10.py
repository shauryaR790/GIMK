import sqlite3

c = sqlite3.connect(r"data/membership.db")
c.row_factory = sqlite3.Row
rows = c.execute(
    """
    select m.member_no, m.full_name, m.due_month, m.membership_start_year,
           m.next_due_year, m.source_page, m.id
    from members m
    where m.member_no in (select member_no from payment_scans where status='scanned')
    order by cast(m.member_no as integer)
    limit 10
    """
).fetchall()
for r in rows:
    pays = c.execute(
        "select year, paid, amount, month from payments where member_id=? order by year",
        (r["id"],),
    ).fetchall()
    print("---")
    print("M.No:", r["member_no"])
    print("Name:", r["full_name"])
    print("Due month:", r["due_month"])
    print("Start year note:", r["membership_start_year"])
    print("Next due year:", r["next_due_year"])
    print("Source page:", r["source_page"])
    if not pays:
        print("  (no year columns)")
    for p in pays:
        if p["paid"]:
            print(f"  {p['year']}: PAID {p['amount']} (month {p['month']})")
        else:
            print(f"  {p['year']}: unpaid")
