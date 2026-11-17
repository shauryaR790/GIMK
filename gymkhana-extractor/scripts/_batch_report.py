import sqlite3

c = sqlite3.connect(r"data/membership.db")
c.row_factory = sqlite3.Row

scans = c.execute("select count(*) from payment_scans where status='scanned'").fetchone()[0]
uniq = c.execute("select count(distinct member_no) from payment_scans where status='scanned'").fetchone()[0]
cost = c.execute("select coalesce(sum(cost_usd),0) from payment_scans").fetchone()[0]
paid = c.execute("select count(*) from payments where paid=1").fetchone()[0]
unpaid = c.execute("select count(*) from payments where paid=0").fetchone()[0]
with_paid = c.execute("select count(distinct member_id) from payments where paid=1").fetchone()[0]
mx = c.execute("select max(page_number) from payment_scans").fetchone()[0]
print(f"scanned={scans} unique={uniq} cost=${cost:.4f} max_page={mx}")
print(f"paid_rows={paid} unpaid_rows={unpaid} members_with_any_paid={with_paid}")
print()
print(f"{'MNo':>4}  {'Name':<30} {'due':>3} {'start':>5} {'next':>4}  payments")
print("-" * 100)
rows = c.execute(
    """
    select m.member_no, m.full_name, m.due_month, m.membership_start_year, m.next_due_year, m.id
    from members m
    where m.member_no in (select member_no from payment_scans where status='scanned')
    order by cast(m.member_no as integer)
    """
).fetchall()
for r in rows:
    pays = c.execute(
        """
        select year, paid, amount from payments
        where member_id=? order by year
        """,
        (r["id"],),
    ).fetchall()
    bits = []
    for p in pays:
        if p["paid"]:
            bits.append(f"{p['year']}:{p['amount'] or '?'}")
        else:
            bits.append(f"{p['year']}:unpaid")
    name = (r["full_name"] or "")[:30]
    print(
        f"{r['member_no']:>4}  {name:<30} {str(r['due_month'] or '-'):>3} "
        f"{str(r['membership_start_year'] or '-'):>5} {str(r['next_due_year'] or '-'):>4}  "
        + (", ".join(bits) if bits else "(no year marks)")
    )
