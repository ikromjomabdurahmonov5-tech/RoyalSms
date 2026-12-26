import hashlib, hmac, os, secrets, sqlite3, time
from fastapi import Request
from fastapi.responses import JSONResponse
from app import *
from ui import PAGES, page, T

db.executescript("""
CREATE TABLE IF NOT EXISTS subs(id INTEGER PRIMARY KEY, user_id INTEGER, name TEXT, pct INTEGER, start INTEGER, stop INTEGER);
CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY, user_id INTEGER, subject TEXT, text TEXT, reply TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, user_id INTEGER, text TEXT, created INTEGER);
INSERT OR IGNORE INTO settings VALUES('plans','Start:50000:2,Standart:70000:4,Pro:100000:5');
""")
for col in ("apikey TEXT", "ips TEXT DEFAULT ''", "ipon INTEGER DEFAULT 1"):
    try: q("ALTER TABLE users ADD COLUMN " + col)
    except sqlite3.OperationalError: pass

def plans():
    return [(n, int(p), int(d)) for n, p, d in (x.split(":") for x in settings()["plans"].split(","))]

def sha(s): return hashlib.sha256(s.encode()).hexdigest()

@app.get("/tariffs")
def tariffs(req: Request):
    u = current(req)
    if not u: return go(req, "/login")
    mine = q("SELECT *, datetime(stop,'unixepoch','+5 hours') till FROM subs WHERE user_id=? AND stop>? ORDER BY start", u["id"], int(time.time())).fetchall()
    return show(req, "tariffs", plans=plans(), mine=mine)

@app.post("/tariffs")
async def buy_plan(req: Request):
    f, u = await form(req), current(req)
    p = next((p for p in plans() if p[0] == f.get("name")), None)
    if not u or not p: return go(req, "/tariffs")
    db.execute("BEGIN")
    if not q("UPDATE users SET balance=balance-? WHERE id=? AND balance>=?", p[1], u["id"], p[1]).rowcount:
        db.execute("ROLLBACK"); return go(req, "/topup", "Balans yetarli emas.")
    start = max(int(time.time()), q("SELECT COALESCE(MAX(stop),0) FROM subs WHERE user_id=?", u["id"]).fetchone()[0])
    q("INSERT INTO subs(user_id,name,pct,start,stop) VALUES(?,?,?,?,?)", u["id"], p[0], p[2], start, start + 30 * 86400)
    db.execute("COMMIT")
    return go(req, "/tariffs", "Tarif sotib olindi.")

@app.get("/profile")
def profile(req: Request):
    if not current(req): return go(req, "/login")
    return show(req, "profile", key=req.session.pop("key", None), ip=req.client.host, site=str(req.base_url))

@app.post("/profile")
async def profile_save(req: Request):
    f, u = await form(req), current(req)
    if not u: return go(req, "/login")
    act = f.get("act")
    if act == "key":
        k = secrets.token_hex(20); q("UPDATE users SET apikey=? WHERE id=?", sha(k), u["id"]); req.session["key"] = k
    elif act == "ip":
        ips = [x.strip() for x in str(f.get("ips")).split(",") if x.strip()][:5]
        q("UPDATE users SET ips=?, ipon=? WHERE id=?", ",".join(ips), int(bool(f.get("ipon"))), u["id"])
    elif act == "pw":
        new = str(f.get("new"))
        if len(new) < 8 or not hmac.compare_digest(hash_pw(str(f.get("old")), u["pw"].split("$")[0]), u["pw"]):
            return go(req, "/profile", "Joriy parol xato yoki yangi parol 8 belgidan qisqa.")
        q("UPDATE users SET pw=? WHERE id=?", hash_pw(new), u["id"])
    return go(req, "/profile", "Saqlandi.")

hits = {}

@app.api_route("/api", methods=["GET", "POST"])
async def public_api(req: Request):
    d = dict(req.query_params)
    if req.method == "POST": d.update(await req.form())
    def err(m, code=400): return JSONResponse({"status": "error", "error": m}, code)
    u = q("SELECT * FROM users WHERE apikey=? AND blocked=0", sha(str(req.headers.get("x-api-key") or d.get("key", "")))).fetchone()
    if not u: return err("Kalit xato", 401)
    recent = [t for t in hits.get(u["id"], []) if time.time() - t < 60]
    if len(recent) >= 120: return err("Juda ko'p so'rov", 429)
    hits[u["id"]] = recent + [time.time()]
    a, ip = d.get("action"), req.client.host
    if u["ipon"]:
        if not u["ips"] and a in ("getnum", "net_getnum"): q("UPDATE users SET ips=? WHERE id=?", ip, u["id"])
        elif u["ips"] and ip not in u["ips"].split(","): return err("IP ruxsat etilmagan", 403)
    ok = lambda **k: {"status": "ok", **k}
    if a == "balance": return ok(balance=u["balance"], currency="UZS")
    if a == "networks": return ok(networks=(await cached("networks")).get("networks", []))
    if a in ("countries", "net_countries"):
        items = await countries("tg" if a == "countries" else d.get("network", ""), u["id"])
        return ok(countries=[{"code": c["code"], "name": c["name"], "stock": c["stock"], "price": c["sale"]} for c in items])
    if a in ("getnum", "net_getnum"):
        net = "tg" if a == "getnum" else d.get("network", "")
        limit = d.get("max_price")
        oid, msg = await purchase(u["id"], net, d.get("code") or d.get("country"), limit=int(limit) if str(limit).isdigit() else None)
        if not oid: return err(msg)
        o = q("SELECT * FROM orders WHERE id=?", oid).fetchone()
        return ok(order_id=oid, phone=o["phone"], price=o["price"])
    oid = str(d.get("order_id", ""))
    find = lambda: q("SELECT * FROM orders WHERE id=? AND user_id=?", oid, u["id"]).fetchone()
    if not find(): return err("Buyurtma topilmadi", 404)
    if a in ("getsms", "net_getsms", "net_cancel"): await check(int(oid), cancel=a == "net_cancel")
    elif a not in ("net_order", "net_finish"): return err("Noma'lum action")
    o = find()
    if a == "net_cancel" and o["status"] != "cancel": return err("Hozircha bekor qilib bo'lmadi")
    return ok(order_id=o["id"], state=o["status"], phone=o["phone"], sms=o["sms"], password=o["password"])

@app.get("/docs")
def docs(req: Request):
    return show(req, "docs", site=str(req.base_url))

@app.get("/support")
def support(req: Request):
    u = current(req)
    if not u: return go(req, "/login")
    return show(req, "support", tickets=q("SELECT * FROM tickets WHERE user_id=? ORDER BY id DESC", u["id"]).fetchall(),
                notes=q("SELECT * FROM notes WHERE user_id=? OR user_id IS NULL ORDER BY id DESC LIMIT 30", u["id"]).fetchall())

@app.post("/support")
async def support_send(req: Request):
    f, u = await form(req), current(req)
    if u: q("INSERT INTO tickets(user_id,subject,text,created) VALUES(?,?,?,?)", u["id"], str(f.get("subject"))[:100], str(f.get("text"))[:3000], int(time.time()))
    return go(req, "/support", "Yuborildi.")

@app.get("/admin/more")
def more(req: Request):
    need_admin(req)
    days = q("SELECT date(created,'unixepoch','+5 hours') d, SUM(price) s FROM orders WHERE status='done' GROUP BY d ORDER BY d DESC LIMIT 7").fetchall()
    return show(req, "more", days=days, top=max([x["s"] for x in days] or [1]), plans=settings()["plans"],
                tickets=q("SELECT t.*, u.login FROM tickets t JOIN users u ON u.id=t.user_id WHERE reply IS NULL").fetchall(),
                log=q("SELECT * FROM log ORDER BY rowid DESC LIMIT 30").fetchall())

@app.post("/admin/more")
async def more_save(req: Request):
    need_admin(req)
    f = await form(req); act = f.get("act"); text = str(f.get("text", "")).strip()
    if act == "plans":
        try:
            assert all(len(x) == 3 and int(x[1]) > 0 and 0 <= int(x[2]) <= 90 for x in (p.split(":") for p in text.split(",")))
        except (AssertionError, ValueError):
            return go(req, "/admin/more", "Format: Nom:narx:foiz, vergul bilan.")
        q("UPDATE settings SET v=? WHERE k='plans'", text)
    elif act == "reply":
        t = q("SELECT * FROM tickets WHERE id=?", f.get("id")).fetchone()
        if t:
            q("UPDATE tickets SET reply=? WHERE id=?", text, t["id"])
            q("INSERT INTO notes(user_id,text,created) VALUES(?,?,?)", t["user_id"], "Murojaatingizga javob: " + text, int(time.time()))
    else:
        login_ = str(f.get("login", "")).strip().lower()
        u = q("SELECT id FROM users WHERE login=?", login_).fetchone()
        if login_ and not u: return go(req, "/admin/more", "Foydalanuvchi topilmadi.")
        q("INSERT INTO notes(user_id,text,created) VALUES(?,?,?)", u["id"] if u else None, text, int(time.time()))
    return go(req, "/admin/more", "Bajarildi.")

# ---------- Sahifalar ----------
F = '<form class="card" method="post">' + T
PAGES["tariffs"] = page('<h2>Tariflar va chegirmalar</h2>{% for s in mine %}<div class="msg">{{s.name}} (-{{s.pct}}%), {{s.till}} gacha</div>{% endfor %}<div class="grid">{% for n,p,d in plans %}' + F + '<b>{{n}}</b><span class="big">{{p}} so\'m</span><p>30 kun davomida har bir raqamga -{{d}}%</p><input type="hidden" name="name" value="{{n}}"><button>Sotib olish</button></form>{% endfor %}</div>')
PAGES["profile"] = page('{% if key %}<div class="msg">Yangi kalit (faqat bir marta ko\'rsatiladi): <b style="word-break:break-all">{{key}}</b></div>{% endif %}' + F + '<h3>API kalit</h3><p class="mut">Manzil: {{site}}api</p><button name="act" value="key">Yangi kalit yaratish</button></form>' + F + '<h3>IP cheklovi</h3><label><input type="checkbox" name="ipon" style="width:auto" {{"checked" if user.ipon}}> Yoqilgan</label><input name="ips" value="{{user.ips}}" placeholder="IP manzillar, vergul bilan (5 tagacha)"><p class="mut">Joriy IP: {{ip}}</p><button name="act" value="ip">Saqlash</button></form>' + F + '<h3>Parolni almashtirish</h3><input type="password" name="old" placeholder="Joriy parol"><input type="password" name="new" placeholder="Yangi parol"><button name="act" value="pw">Almashtirish</button></form>')
PAGES["support"] = page(F + '<h3>Yangi murojaat</h3><input name="subject" placeholder="Mavzu" required><input name="text" placeholder="Xabar" maxlength="3000" required><button>Adminga yuborish</button></form><h3>Bildirishnomalar</h3>{% for n in notes %}<div class="card">{{n.text}}</div>{% else %}<p>Xabar yo\'q.</p>{% endfor %}<h3>Murojaatlarim</h3>{% for t in tickets %}<div class="card"><b>{{t.subject}}</b><p>{{t.text}}</p><p class="mut">{{t.reply or "Javob kutilmoqda"}}</p></div>{% endfor %}')
PAGES["docs"] = page('<div class="card"><h2>API hujjati</h2><p>Manzil: <b>{{site}}api</b> (GET yoki POST). Kalit: <b>X-API-Key</b> sarlavhasi yoki key parametri.</p><div class="scroll"><table><tr><th>action<th>Parametrlar{% for a,p in [("balance",""),("networks",""),("countries",""),("net_countries","network"),("getnum","code, max_price"),("net_getnum","network, country, max_price"),("getsms","order_id"),("net_getsms","order_id"),("net_order","order_id"),("net_cancel","order_id"),("net_finish","order_id")] %}<tr><td>{{a}}<td>{{p}}{% endfor %}</table></div><p>Javob: {"status":"ok", ...} yoki {"status":"error","error":"..."}. Holatlar: wait, done, cancel.</p></div>')
PAGES["more"] = page('<div class="card"><h3>So\'nggi savdo (7 kun)</h3>{% for x in days %}<p>{{x.d}}: {{x.s}} so\'m<span style="display:block;height:10px;background:var(--acc);width:{{x.s*100//top}}%"></span></p>{% else %}<p>Savdo yo\'q.</p>{% endfor %}</div>' + F + '<h3>Tariflar (Nom:narx:chegirma)</h3><input name="text" value="{{plans}}"><button name="act" value="plans">Saqlash</button></form>' + F + '<h3>Xabar yuborish</h3><input name="login" placeholder="Login (bo\'sh qolsa hammaga)"><input name="text" placeholder="Xabar" required><button name="act" value="note">Yuborish</button></form>{% for t in tickets %}' + F + '<b>{{t.login}}: {{t.subject}}</b><p>{{t.text}}</p><input type="hidden" name="id" value="{{t.id}}"><input name="text" placeholder="Javob" required><button name="act" value="reply">Javob berish</button></form>{% endfor %}<div class="card scroll"><h3>Admin jurnali</h3><table>{% for l in log %}<tr><td>{{l.at}}<td>{{l.what}}{% endfor %}</table></div>')
