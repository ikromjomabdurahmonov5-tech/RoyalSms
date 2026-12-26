"""Xavfsizlik va pul bilan bog'liq testlar. Vaqtinchalik bazada ishlaydi."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["DATA_DIR"] = tempfile.mkdtemp()     # vaqtinchalik baza
os.environ.update(ADMIN_LOGIN="ikromjon", ADMIN_PASS="ikromjon2010", API_KEY="test", HTTPS="0", BEHIND_PROXY="0")
import app as A, db, ops, services, upstream

upstream.api = lambda action, **p: None          # API ishlamayapti deb faraz qilamiz
c = A.app.test_client()
c.get("/login")

def post(url, **data):
    with c.session_transaction() as s:
        data["csrf"] = s["csrf"]
    return c.post(url, data=data, follow_redirects=True)

assert c.post("/login", data={"login": "x", "pw": "y"}).status_code == 302   # CSRF yo'q
post("/register", name="T", phone="1", tg="", login="pul", pw="parol1234", pw2="parol1234")
uid = db.q("SELECT id FROM users WHERE login='pul'", one=True)["id"]
assert c.get("/admin").status_code == 403
assert c.get("/admin/settings").status_code == 403
assert c.get("/").headers["X-Frame-Options"] == "DENY"

# API javob bermasa, pul qaytishi shart
db.q("UPDATE users SET balance=5000 WHERE id=?", (uid,))
with A.app.test_request_context():
    from flask import g
    g.user = db.q("SELECT * FROM users WHERE id=?", (uid,), True)
    order, error = services.purchase("tg", {"code": "ID", "name": "Indonesia", "price": 1000})
assert order is None and error
assert db.q("SELECT balance FROM users WHERE id=?", (uid,), True)["balance"] == 5000

# pul faqat bir marta qaytadi
oid = db.q("INSERT INTO orders(user_id,net,price,status,created) VALUES(?,'ig',700,'wait',0)", (uid,))
row = db.q("SELECT * FROM orders WHERE id=?", (oid,), True)
services.refund(row)
services.refund(row)
assert db.q("SELECT balance FROM users WHERE id=?", (uid,), True)["balance"] == 5700

assert os.path.exists(ops.backup())
print("XAVFSIZLIK TESTLARI O'TDI")
