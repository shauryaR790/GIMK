import json
import sqlite3
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
db = sqlite3.connect(ROOT / "data" / "habsos.db")

jar = CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
req = urllib.request.Request(
    "http://localhost:8787/api/auth/login",
    data=json.dumps({"email": "admin@habs.cafe", "password": "habsos-admin"}).encode(),
    headers={"Content-Type": "application/json"},
    method="POST",
)
with opener.open(req) as res:
    json.loads(res.read().decode())


def profile(name: str):
    member_id = db.execute("select id from customers where name=?", (name,)).fetchone()[0]
    req = urllib.request.Request(f"http://localhost:8787/api/gym/members/{member_id}")
    with opener.open(req) as res:
        return json.loads(res.read().decode())


for name in ("A.B.Chudasma", "Gumansingh V. Waghela"):
    data = profile(name)
    m = data["member"]
    paid = [y for y in (data.get("registerPayments") or []) if y.get("paid")]
    print(
        name,
        {
            "registerNo": m.get("registerNo"),
            "due": m.get("registerDueMonthLabel"),
            "page": m.get("registerPage"),
            "status": m.get("registerStatus"),
            "street": m.get("street"),
            "paidYears": [y["year"] for y in paid],
            "yearCount": len(data.get("registerPayments") or []),
        },
    )

req = urllib.request.Request("http://localhost:8787/api/gym/members?filter=ACTIVE")
with opener.open(req) as res:
    people = json.loads(res.read().decode())["members"]
print("active", len(people))
print(
    "meta/pays",
    db.execute("select count(*) from member_register_meta").fetchone()[0],
    db.execute("select count(*) from member_register_payments").fetchone()[0],
)
print(
    "pending tagged",
    db.execute("select count(*) from customers where tags like '%review_pending%'").fetchone()[0],
)
