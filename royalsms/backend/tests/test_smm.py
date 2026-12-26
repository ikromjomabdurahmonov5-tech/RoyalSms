"""SMM: yuklash, xarid, pul qaytishi. Soxta panel bilan."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["DATA_DIR"] = tempfile.mkdtemp()
os.environ.update(API_KEY="test", SMM_API_URL="http://x", SMM_API_KEY="k", HTTPS="0", BEHIND_PROXY="0")
os.environ.pop("SMM_RATE", None)
import app as A, db, smm, upstream

upstream.api = lambda action, **p: None
state = {"add": {"order": 55}, "status": {"status": "Partial", "remains": "50"}}
LIST = [{"service": 1, "name": "Obunachi", "category": "Telegram obunachi", "rate": "1000", "min": "10", "max": "1000"},
        {"service": 2, "name": "Like", "category": "📸 Instagram Like", "rate": "500", "min": "10", "max": "500"}]
smm.api = lambda action, **p: {"services": LIST, "balance": {"balance": "1", "currency": "UZS"}}.get(action) or state[action]

c = A.app.test_client()
c.get("/login")
def post(url, **d):
    with c.session_transaction() as s: d["csrf"] = s["csrf"]
    return c.post(url, data=d, follow_redirects=True)
post("/register", name="T", phone="1", tg="", login="smmuser", pw="parol1234", pw2="parol1234")
bal = lambda: db.q("SELECT balance FROM users WHERE login='smmuser'", one=True)[0]
db.q("UPDATE users SET balance=1000 WHERE login='smmuser'")
for u in ["/services", "/smm", "/smm?net=telegram", "/smm?net=telegram&cat=subs", "/smm/orders", "/buy", "/orders"]:
    assert c.get(u).status_code == 200, u
assert [n["code"] for n in smm.networks()] == ["telegram", "instagram"]
g = smm.group_of
assert g("telegram", "O‘zbek obunachilari ( ⭐ Aktiv )", "x") == "uzsubs"
assert g("telegram", "O'zbek Xizmatlar", "x") == "uz"
for title, code in [("Telegram Obunachilar", "subs"), ("Obunachilar ( 🚩 Turli davlatlar )", "subs"),
                    ("Premium Obunachilar", "premium"), ("Ko'rishlar ( Prasmotr )", "views"), ("Reaksiyalar", "reactions"),
                    ("Botlar uchun - ( /start )", "bots"), ("Kamentariya | Sharthlar", "comments"),
                    ("Ulshishlar ( Share )", "share"), ("Boost ( Kanal/Guruhga )", "boost"), ("So'rovnomaga ovoz | Like", "poll")]:
    print(title, g("telegram", title, ""))
assert g("instagram", "Kamentariya | Like", "") == "comments" and g("youtube", "Shorts ko‘rishlar", "") == "shorts"
post("/smm?net=telegram", service="1", link="@kanal", quantity="5", shown="7")      # min dan kam
post("/smm?net=telegram", service="1", link="@kanal", quantity="100", shown="1")    # soxta narx
assert bal() == 1000
post("/smm?net=telegram", service="1", link="@kanal", quantity="100", shown="130")
assert bal() == 870
oid = db.q("SELECT id FROM smm_orders", one=True)[0]
post(f"/smm/orders/{oid}"); post(f"/smm/orders/{oid}")
assert bal() == 935                                                                 # yarmi bir marta qaytdi
state["add"] = {"error": "not enough funds"}
post("/smm?net=telegram", service="1", link="@kanal", quantity="100", shown="130")
assert bal() == 935
state["add"] = None
post("/smm?net=telegram", service="1", link="@kanal", quantity="100", shown="130")
assert bal() == 805 and db.q("SELECT COUNT(*) FROM tickets", one=True)[0] == 1
assert c.get("/smm/orders").status_code == 200
print("SMM TESTLARI O'TDI")

# Foydalanuvchi SMM API'si
state.update(add={"order": 77}, status={"status": "Completed"})
db.q("UPDATE users SET balance=1000 WHERE login='smmuser'")
post("/profile", do="smmkey"); post("/profile", do="key")
u = db.q("SELECT apikey,smmkey FROM users WHERE login='smmuser'", one=True)
assert u["smmkey"] and u["apikey"] and u["smmkey"] != u["apikey"]
bot = A.app.test_client()
call = lambda **d: bot.post("/api/v2", data=d).get_json()
assert "error" in call(key=u["apikey"], action="balance")                           # raqam kaliti o'tmaydi
assert bot.get(f"/api?key={u['smmkey']}&action=balance").status_code == 401         # va aksincha
k = u["smmkey"]
assert call(key=k, action="balance")["balance"] == "1000"
assert call(key=k, action="services")[0]["rate"] == "1300.0"
n = call(key=k, action="add", service=1, link="@kanal", quantity=100)["order"]
assert bal() == 870 and call(key=k, action="status", order=n) == {"status": "Completed", "charge": "130", "currency": "UZS", "remains": "0"}
assert str(n) in call(key=k, action="status", orders=str(n))
assert "error" in call(key=k, action="add", service=1, link="@kanal", quantity=1)
for url in ("/profile", "/docs"):
    assert c.get(url).status_code == 200
print("SMM API TESTLARI O'TDI")
