import sqlite3

c = sqlite3.connect(r"data/membership.db")
print("scans", c.execute("select count(*) from payment_scans").fetchone()[0])
print("unique", c.execute("select count(distinct member_no) from payment_scans").fetchone()[0])
print("top member_nos:")
for r in c.execute(
    "select member_no, count(*) as n from payment_scans group by member_no order by n desc limit 25"
):
    print(r)
print("len>4:")
for r in c.execute(
    "select member_no, count(*) from payment_scans where length(member_no)>4 group by member_no"
):
    print(r)

roster = {
    str(r[0])
    for r in c.execute(
        "select member_no from members where notes like 'roster:%' or notes like 'roster%'"
    )
}
print("roster count", len(roster))
scanned = [r[0] for r in c.execute("select distinct member_no from payment_scans")]
ok = sum(1 for m in scanned if m in roster)
print("scanned unique in roster", ok, "of", len(scanned))
print("cost", c.execute("select coalesce(sum(cost_usd),0) from payment_scans").fetchone()[0])
print("max page", c.execute("select max(page_number) from payment_scans").fetchone()[0])
