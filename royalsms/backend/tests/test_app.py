import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["DATA_DIR"] = tempfile.mkdtemp()     # vaqtinchalik baza
os.environ.update(ADMIN_LOGIN="ikromjon", ADMIN_PASS="ikromjon2010", API_KEY="test", HTTPS="0", BEHIND_PROXY="0")
import app as A, upstream, db

def fake(action, **p):
    return {"status": "ok", "balance": 1, "networks": [{"code": "ig", "name": "Instagram"}],
            "countries": [{"code": "1", "name": "Kenya", "price": 1000, "stock": 5}],
            "order_id": 7, "hash": "h", "phone": "+254", "sms": "1234"}
upstream.api = fake

def client(login, pw):
    c = A.app.test_client()
    c.get("/login")
    def post(url, **d):
        with c.session_transaction() as s: d["csrf"] = s["csrf"]
        return c.post(url, data=d, follow_redirects=True)
    if login: post("/login", login=login, pw=pw)
    return c, post

c, post = client(None, None)
assert c.get("/").status_code == 200
c.get("/register")
post("/register", name="T", phone="1", tg="@t", login="tester", pw="parol1234", pw2="parol1234")
for u in ["/", "/buy", "/buy?net=ig", "/orders", "/topup", "/plans", "/support", "/notes", "/profile", "/docs"]:
    assert c.get(u).status_code == 200, u
db.q("UPDATE users SET balance=10000 WHERE login='tester'")
post("/buy?net=tg", code="1", shown="1300")
o = db.q("SELECT * FROM orders", one=True)
assert o and o["price"] == 1300
post(f"/orders/{o['id']}")
assert db.q("SELECT code FROM orders", one=True)["code"] == "1234"
post("/support", subject="s", body="b")
post("/profile", do="key")
key = db.q("SELECT apikey FROM users WHERE login='tester'", one=True)["apikey"]
assert c.get(f"/api?key={key}&action=balance").json["balance"] == 8700
a, apost = client("ikromjon", "ikromjon2010")
assert a.get("/admin").status_code == 200
assert c.get("/admin").status_code == 403
for u in ["/admin", "/admin/receipts", "/admin/users", "/admin/orders?status=done", "/admin/tickets", "/admin/settings", "/admin/users/2"]:
    assert a.get(u).status_code == 200, u
apost("/admin/settings", tg_markup="40", other_markup="30", smm_markup="30", card="1", owner="x", price1="60000", pct1="2", price2="70000", pct2="4", price3="100000", pct3="5")
assert db.setting("tg_markup") == "40" and db.plans()[1][1] == 60000
post("/plans", plan="1")
apost("/admin/users/2", do="balance", sum="100000")
post("/plans", plan="1")
assert db.q("SELECT plan FROM users WHERE id=2", one=True)["plan"] == 1
print("HAMMA TEST O'TDI")
