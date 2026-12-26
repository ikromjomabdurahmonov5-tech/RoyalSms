"""Ma'lumotlar bazasi"""
import os, secrets, sqlite3, time
from werkzeug.security import generate_password_hash
from config import DB, PLANS


def q(sql, args=(), one=False):
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    with c:
        cur = c.execute(sql, args)
        res = cur.fetchone() if one else cur.fetchall()
        if sql.lstrip()[:6].upper() == "INSERT": res = cur.lastrowid
        elif sql.lstrip()[:6].upper() == "UPDATE": res = cur.rowcount
    c.close()
    return res

def init():
    for s in [
        "users(id INTEGER PRIMARY KEY, login TEXT UNIQUE, name TEXT, phone TEXT, pw TEXT, balance INTEGER DEFAULT 0, blocked INTEGER DEFAULT 0, admin INTEGER DEFAULT 0, plan INTEGER DEFAULT 0, plan_until INTEGER DEFAULT 0)",
        "orders(id INTEGER PRIMARY KEY, user_id INTEGER, ext TEXT, hash TEXT, net TEXT, country TEXT, phone TEXT, price INTEGER, cost REAL, code TEXT, password TEXT, status TEXT, created INTEGER)",
        "topups(id INTEGER PRIMARY KEY, user_id INTEGER, sum INTEGER, file TEXT, status TEXT, created INTEGER)",
        "tickets(id INTEGER PRIMARY KEY, user_id INTEGER, subject TEXT, body TEXT, reply TEXT, created INTEGER)",
        "settings(k TEXT PRIMARY KEY, v TEXT)"]:
        q("CREATE TABLE IF NOT EXISTS " + s)
    q("CREATE TABLE IF NOT EXISTS smm_orders(id INTEGER PRIMARY KEY, user_id INTEGER, ext TEXT, service TEXT, name TEXT, net TEXT, link TEXT, quantity INTEGER, price INTEGER, cost REAL, status TEXT, created INTEGER)")
    try: q("ALTER TABLE smm_orders ADD COLUMN remains INTEGER DEFAULT 0")
    except sqlite3.OperationalError: pass
    q("CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, user_id INTEGER, text TEXT, created INTEGER, seen INTEGER DEFAULT 0)")
    for col in ("tg TEXT DEFAULT ''", "apikey TEXT DEFAULT ''", "ips TEXT DEFAULT ''", "smmkey TEXT DEFAULT ''", "iplock INTEGER DEFAULT 1"):
        try: q("ALTER TABLE users ADD COLUMN " + col)
        except sqlite3.OperationalError: pass
    for i, (_, price, pct) in PLANS.items():
        q("INSERT OR IGNORE INTO settings VALUES(?,?)", (f"price{i}", str(price)))
        q("INSERT OR IGNORE INTO settings VALUES(?,?)", (f"pct{i}", str(pct)))
    for k, v in {"tg_markup": "30", "other_markup": "30", "smm_markup": "30", "card": "0000 0000 0000 0000", "owner": "Karta egasi", "secret": secrets.token_hex(32)}.items():
        q("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, v))
    login = os.getenv("ADMIN_LOGIN", "ikromjon")
    if not q("SELECT 1 FROM users WHERE admin=1", one=True):
        q("INSERT INTO users(login,name,pw,admin) VALUES(?,?,?,1)", (login, "Admin", generate_password_hash(os.getenv("ADMIN_PASS", "ikromjon2010"))))

def note(uid, text): q("INSERT INTO notes(user_id,text,created) VALUES(?,?,?)", (uid, text, int(time.time())))

def plans():
    out = {}
    for i, (name, _, _) in PLANS.items():
        pct = float(setting(f"pct{i}"))
        out[i] = (name, int(setting(f"price{i}")), int(pct) if pct.is_integer() else pct)
    return out


def setting(k): return q("SELECT v FROM settings WHERE k=?", (k,), True)["v"]
