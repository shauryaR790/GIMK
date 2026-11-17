import sqlite3

c = sqlite3.connect(r"data/membership.db")
scanned = sorted(
    {
        int("".join(ch for ch in r[0] if ch.isdigit()) or 0)
        for r in c.execute("select distinct member_no from payment_scans where status='scanned'")
    }
)
print("COUNT", len(scanned))
print("FULL SEQUENCE (sorted by M.No):")
print(", ".join(f"{n:03d}" if n < 1000 else str(n) for n in scanned))
print()
# Real gaps vs roster in the low band we've been covering
roster = {
    int("".join(ch for ch in r[0] if ch.isdigit()) or 0)
    for r in c.execute("select member_no from members")
}
hi = max((n for n in scanned if n <= 100), default=0)
missing_roster = sorted(n for n in range(1, hi + 1) if n in roster and n not in set(scanned))
print(f"In roster but NOT scanned yet (001-{hi:03d}):")
print(", ".join(f"{n:03d}" for n in missing_roster) if missing_roster else "none")
