"""RoyalSms: sayt + Telegram bot + Mini App, hammasi bitta faylda.

Ishga tushirish:  python royal.py
Kutubxonalar:     python -m pip install flask requests waitress
Kalitlar:         data/.env (yoki eski backend/data/.env)

Mundarija: SOZLAMALAR, BAYROQLAR, LOG VA ZAXIRA, MA'LUMOTLAR BAZASI, RAQAM API (numbers.net.uz), SMM XIZMATLAR, RAQAM NARXI VA BUYURTMA, SAYT ASOSI, KIRISH / RO'YXATDAN O'TISH, FOYDALANUVCHI SAHIFALARI, ADMIN PANEL, RAQAM API (/api), SMM SAHIFALARI, SMM API (/api/v2), AI YORDAMCHI, TELEGRAM MINI APP, TELEGRAM BOT, ISHGA TUSHIRISH, SAHIFALAR (HTML), DIZAYN (CSS)
"""
import os
import glob
import logging
import sqlite3
import time
from logging.handlers import RotatingFileHandler
import secrets
from werkzeug.security import generate_password_hash, check_password_hash
import requests
import math
import re
import unicodedata
import uuid
from flask import g, Response, Flask, request, session, redirect, flash, abort, send_from_directory, render_template, jsonify, render_template_string
from functools import wraps
from jinja2 import DictLoader
import json
import hashlib
import hmac
from urllib.parse import parse_qsl
import html
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor


# ======================================================================
#  SOZLAMALAR
# ======================================================================

BACKEND = os.path.dirname(os.path.abspath(__file__))
# .env, baza, cheklar, loglar: "data" papkasi (eski "backend/data" bo'lsa o'sha ishlatiladi)
OLD = os.path.join(BACKEND, "backend", "data")
BASE = os.getenv("DATA_DIR") or (os.path.join(BACKEND, "data") if os.path.isdir(os.path.join(BACKEND, "data")) or not os.path.isdir(OLD) else OLD)
os.makedirs(BASE, exist_ok=True)
if os.path.exists(f"{BASE}/.env"):
    for line in open(f"{BASE}/.env", encoding="utf-8"):
        if "=" in line and not line.startswith("#"):
            k, v = line.strip().split("=", 1)
            os.environ.setdefault(k, v)


API_KEY = os.getenv("API_KEY", "")

DB = f"{BASE}/royalsms.db"

UPLOADS = f"{BASE}/uploads"

PLANS = {1: ("Start", 50000, 2), 2: ("Standart", 70000, 4), 3: ("Pro", 100000, 5)}
os.makedirs(UPLOADS, exist_ok=True)


# ======================================================================
#  BAYROQLAR
# ======================================================================

NAMES = dict(pair.split(":") for pair in (
    "indonesia:id,philippines:ph,kenya:ke,canada:ca,morocco:ma,south africa:za,brazil:br,zimbabwe:zw,azerbaijan:az,"
    "cameroon:cm,chile:cl,israel:il,malaysia:my,united kingdom:gb,uzbekistan:uz,myanmar:mm,angola:ao,argentina:ar,"
    "nigeria:ng,bangladesh:bd,colombia:co,india:in,united states:us,usa:us,yemen:ye,niger:ne,china:cn,ecuador:ec,"
    "nepal:np,tanzania:tz,ethiopia:et,senegal:sn,afghanistan:af,russia:ru,kazakhstan:kz,kyrgyzstan:kg,tajikistan:tj,"
    "turkmenistan:tm,ukraine:ua,turkey:tr,germany:de,france:fr,italy:it,spain:es,poland:pl,netherlands:nl,"
    "pakistan:pk,iran:ir,iraq:iq,egypt:eg,algeria:dz,vietnam:vn,thailand:th,cambodia:kh,laos:la,japan:jp,"
    "south korea:kr,mexico:mx,peru:pe,venezuela:ve,bolivia:bo,paraguay:py,uruguay:uy,guatemala:gt,panama:pa,"
    "haiti:ht,sudan:sd,ghana:gh,uganda:ug,zambia:zm,mali:ml,chad:td,somalia:so,sri lanka:lk,saudi arabia:sa,"
    "united arab emirates:ae,georgia:ge,armenia:am,mongolia:mn,romania:ro,sweden:se,portugal:pt,australia:au"
).split(","))


def iso(country):
    code = str(country.get("code", ""))
    if len(code) == 2 and code.isalpha():
        return code.lower()
    return NAMES.get(str(country.get("name", "")).strip().lower(), "")


# ======================================================================
#  LOG VA ZAXIRA
# ======================================================================

log = logging.getLogger("royalsms")
log.setLevel(logging.INFO)
_format = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
for _handler in (RotatingFileHandler(f"{BASE}/royalsms.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"),
                 logging.StreamHandler()):
    _handler.setFormatter(_format)
    log.addHandler(_handler)


def backup(keep=7):
    """Bugungi nusxa bo'lmasa yaratadi, eng oxirgi `keep` tasini saqlaydi."""
    folder = f"{BASE}/backups"
    os.makedirs(folder, exist_ok=True)
    target = f"{folder}/royalsms-{time.strftime('%Y-%m-%d')}.db"
    if os.path.exists(target):
        return target
    source, copy = sqlite3.connect(DB), sqlite3.connect(target + ".tmp")
    try:
        source.backup(copy)
    finally:
        source.close()
        copy.close()
    os.replace(target + ".tmp", target)
    for old in sorted(glob.glob(f"{folder}/royalsms-*.db"))[:-keep]:
        os.remove(old)
    log.info("Zaxira nusxa: %s", target)
    return target


# ======================================================================
#  MA'LUMOTLAR BAZASI
# ======================================================================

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


# ======================================================================
#  RAQAM API (numbers.net.uz)
# ======================================================================

def numapi_api(action, **p):
    try:
        r = requests.post("https://numbers.net.uz/api", headers={"X-API-Key": API_KEY}, data={"action": action, **p}, timeout=20).json()
        return r if isinstance(r, dict) else None
    except (requests.RequestException, ValueError):
        return None

def ok(r): return bool(r) and r.get("status") == "ok"

cache = {}

def numapi_cached(key, fn):
    if key not in cache or time.time() - cache[key][0] > 60:
        val = fn()
        if not val: return val
        cache[key] = (time.time(), val)
    return cache[key][1]

def items(x): return list(x.values()) if isinstance(x, dict) else (x or [])

def numapi_networks():
    r = numapi_cached("nets", lambda: (lambda x: x if ok(x) else None)(numapi_api("networks")))
    others = [(n["code"], n["name"]) for n in items((r or {}).get("networks")) if n["code"].lower() not in ("tg", "telegram")]
    return [("tg", "Telegram")] + others

def countries(net):
    def load():
        r = numapi_api("countries") if net == "tg" else numapi_api("net_countries", network=net)
        return items(r.get("countries")) if ok(r) else None
    rows = [c for c in numapi_cached("c:" + net, load) or [] if c.get("stock")]
    return sorted(rows, key=lambda c: float(c["price"]))


# ======================================================================
#  SMM XIZMATLAR
# ======================================================================

# (kod, nomi, logo, rang, kategoriya nomidagi kalit so'zlar)
NETS = [
    ("telegram", "Telegram", "telegram", "#229ed9", r"telegram|телеграм|\btg\b"),
    ("tgstars", "Telegram Stars", "telegram", "#f59e0b", r"stars olish|telegram stars"),
    ("tgpremium", "Telegram Premium", "telegram", "#8b5cf6", r"premium olish"),
    ("tggift", "Telegram Gift", "telegram", "#ec4899", r"giftlar|\bgift\b"),
    ("instagram", "Instagram", "instagram", "#d6336c", r"instagram|инстаграм|\binsta\b"),
    ("tiktok", "TikTok", "tiktok", "#111", r"tik\s*-?tok|тик\s*ток"),
    ("youtube", "YouTube", "youtube", "#f00", r"you\s*tube|ютуб"),
    ("facebook", "Facebook", "facebook", "#1877f2", r"facebook|фейсбук"),
    ("twitter", "Twitter (X)", "x", "#111", r"twitter|\bx\b"),
    ("whatsapp", "WhatsApp", "whatsapp", "#25d366", r"whats\s*app"),
    ("vk", "VK", "vk", "#07f", r"\bvk\b|vkontakte|вконтакте"),
    ("threads", "Threads", "threads", "#111", r"threads"),
    ("discord", "Discord", "discord", "#5865f2", r"discord"),
    ("twitch", "Twitch", "twitch", "#9146ff", r"twitch"),
    ("spotify", "Spotify", "spotify", "#1db954", r"spotify"),
    ("likee", "Likee", "", "#ff3d71", r"likee"),
    ("snapchat", "Snapchat", "snapchat", "#d9b800", r"snapchat"),
    ("linkedin", "LinkedIn", "linkedin", "#0a66c2", r"linkedin"),
    ("other", "Boshqa xizmatlar", "", "#6366f1", r""),
]
TYPES = ("default", "package", "custom comments", "poll")

# Tarmoq ichidagi bo'limlar: (kod, emoji, nomi, kalit so'zlar). Matn kichik harfda, tutuq belgisisiz.
SUBS = r"obunachi|subscri|follow|member|подписч|\bazo"
VIEWS = r"korish|prasmotr|prosmotr|view|watch|просмотр"
LIKES = r"layk|\blikes?\b|лайк"
COMMENTS = r"kament|komment|comment|izoh|sharh|sharth|коммент"
SHARES = r"ulash|ulsh|share|repost|\bsave|saqla|axvat|ahvat|qamrov|reach"
STORY = r"istori|\bstor(y|ies)\b|сторис"
UZ = r"\buz\b|ozbek|o zbek|uzbek|узбек|🇺🇿"
GROUPS = {
    "telegram": [
        ("uzsubs", "⭐", "O‘zbek obunachilari (Aktiv)", rf"(?=.*({UZ}))(?=.*({SUBS}))(?=.*(aktiv|activ))"),
        ("uz", "🇺🇿", "O‘zbek xizmatlar", UZ),
        ("subs", "👤", "Telegram obunachilar", SUBS),
        ("countries", "🚩", "Obunachilar (turli davlatlar)", r"davlat|countr|arab|hind|india|rossiya|russia|amerika|aqsh|ukraina|xitoy|yevropa|qozoq|turk|\brus\b"),
        ("active", "📊", "Obunachilar (aktiv uchun)", r"aktiv|activ"),
        ("premium", "💫", "Premium obunachilar", r"premium|\bprem\b|\bprm\b"),
        ("views", "👁", "Ko‘rishlar (Prasmotr)", VIEWS),
        ("reactions", "🔥", "Reaksiyalar", r"reaksi|reaction|реакц|emoji"),
        ("story", "📖", "Istoriya xizmatlari", STORY),
        ("bots", "🤖", "Botlar uchun (/start)", r"/start|\bstart|botlar|bot uchun|botga|bot global"),
        ("comments", "✉️", "Kamentariya | Sharhlar", COMMENTS),
        ("share", "✈️", "Ulashishlar (Share)", SHARES),
        ("boost", "📣", "Boost (Kanal/Guruhga)", r"boost|буст"),
        ("poll", "📊", "So‘rovnomaga ovoz | Like", r"sorov|ovoz|\bpoll|\bvote|голос"),
    ],
    "instagram": [
        ("subs", "👤", "Obunachilar", SUBS), ("views", "👁", "Ko‘rishlar (Prasmotr)", VIEWS),
        ("likes", "❤️", "Layklar (Like)", LIKES), ("share", "📈", "Axvat | Repost | Save", SHARES),
        ("story", "📘", "Istoriya xizmatlar", STORY), ("comments", "✉️", "Kamentariya | Like", COMMENTS),
    ],
    "tiktok": [
        ("subs", "👤", "Obunachilar", SUBS), ("views", "👁", "Ko‘rishlar", VIEWS), ("likes", "❤️", "Like", LIKES),
        ("share", "✈️", "Ulashish | Saqlash", SHARES), ("other", "📊", "Qo‘shimcha", r""),
        ("comments", "💬", "TikTok Kament", COMMENTS),
    ],
    "youtube": [
        ("subs", "👤", "Obunachilar", SUBS), ("views", "👁", "Ko‘rishlar", VIEWS),
        ("shorts", "🎬", "Shorts ko‘rishlar", rf"(?=.*shorts)(?=.*({VIEWS}))"),
        ("likes", "❤️", "Like", LIKES), ("comments", "✉️", "Kamentlar", COMMENTS),
    ],
}
GENERIC = [("subs", "👤", "Obunachilar", SUBS), ("views", "👁", "Ko‘rishlar", VIEWS), ("likes", "❤️", "Like", LIKES),
           ("comments", "✉️", "Kamentlar", COMMENTS), ("share", "✈️", "Ulashishlar", SHARES)]
# Tekshirish tartibi: aniqrog'i oldin ("Kamentariya | Like" izohga tushishi kerak)
ORDER = ("uzsubs", "uz", "poll", "boost", "bots", "story", "comments", "reactions", "share", "shorts",
         "views", "likes", "premium", "active", "countries", "subs")
_cache = {}


def configured():
    return bool(os.getenv("SMM_API_URL") and os.getenv("SMM_API_KEY"))


def panel_api(action, **p):
    if not configured():
        return None
    try:
        return requests.post(os.getenv("SMM_API_URL"), data={"key": os.getenv("SMM_API_KEY"), "action": action, **p},
                             headers={"User-Agent": "RoyalSms/1.0"}, timeout=30).json()
    except (requests.RequestException, ValueError):
        return None


def panel_cached(key, seconds, load):
    """API javob bermasa oxirgi yaxshi ro'yxat qoladi."""
    at, value = _cache.get(key, (0, None))
    if time.time() - at > seconds:
        fresh = load()
        value = fresh if fresh else value
        _cache[key] = (time.time() if fresh else time.time() - seconds + 30, value)
    return value


def multiplier():
    """Panel valyutasini so'mga o'girish. None: valyuta so'm emas va SMM_RATE yozilmagan."""
    if os.getenv("SMM_RATE"):
        return float(os.getenv("SMM_RATE"))

    def load():
        r = panel_api("balance")
        return str(r.get("currency") or "UZS") if isinstance(r, dict) and "balance" in r else None

    cur = panel_cached("currency", 600, load)
    if cur is None:
        return None
    if cur.upper().replace("'", "").replace("‘", "") in ("UZS", "SOM", "SUM", "СУМ", "СЎМ"):
        return 1.0
    log.error("SMM panel valyutasi %s. .env ga SMM_RATE (1 %s necha so'm) yozing.", cur, cur)
    return None


def detect(*texts):
    for text in texts:
        t = unicodedata.normalize("NFKC", text).lower()
        # Stars/Premium/Gift avval: ular oddiy "telegram" kalit so'zidan aniqroq
        for code, *_, pattern in sorted(NETS[:-1], key=lambda n: not n[0].startswith("tg")):
            if re.search(pattern, t):
                return code
    return "other"


def group_list(net):
    rows = GROUPS.get(net, GENERIC)
    return rows if any(r[0] == "other" for r in rows) else rows + [("other", "📦", "Qo‘shimcha", r"")]


def group_of(net, category, name):
    rules = {code: pattern for code, _, _, pattern in group_list(net)}
    for text in (category, name):   # avval API kategoriyasi, keyin xizmat nomi
        t = re.sub(r"['‘’ʻʼ`]", "", unicodedata.normalize("NFKC", text).lower())
        if net == "tiktok" and re.search(r"jonli efir|batil", t):
            return "other"
        if net == "telegram" and re.search(r"obunachi(lar)? \+", t) and not re.search(UZ, t):
            return "subs"   # aralash paketlar: obunachi + ko'rish/reaksiya
        for code in ORDER:
            if code in rules and re.search(rules[code], t):
                return code
    return "other"


def panel_groups(net):
    count = {}
    for s in services():
        if s["net"] == net:
            count[s["group"]] = count.get(s["group"], 0) + 1
    return [{"code": c, "icon": i, "name": n, "count": count[c]} for c, i, n, _ in group_list(net) if c in count]


def parse(rows):
    out = []
    for s in rows:
        try:
            item = {"id": str(s["service"]), "name": str(s["name"]), "category": str(s.get("category") or ""),
                    "type": str(s.get("type") or "Default").strip().lower(), "rate": float(s["rate"]),
                    "min": int(float(s.get("min") or 1)), "max": int(float(s.get("max") or 1))}
        except (KeyError, TypeError, ValueError):
            continue
        if item["type"] in TYPES and item["rate"] > 0:
            item["net"] = detect(item["category"], item["name"])
            item["group"] = group_of(item["net"], item["category"], item["name"])
            out.append(item)
    return out


def services():
    def load():
        r = panel_api("services")
        return parse(r) if isinstance(r, list) else None
    return panel_cached("services", 600, load) or []


def panel_networks():
    count = {}
    for s in services():
        count[s["net"]] = count.get(s["net"], 0) + 1
    return [{"code": c, "name": n, "logo": i, "color": col, "count": count[c]} for c, n, i, col, _ in NETS if c in count]


def cost(s, quantity, mult):
    units = 1 if s["type"] == "package" else quantity / 1000
    return s["rate"] * units * mult


def price(s, quantity, mult):
    value = cost(s, quantity, mult) * (1 + float(setting("smm_markup")) / 100)
    return max(1, int(math.ceil(round(value, 4))))


def panel_purchase(uid, sid, link, quantity, comments, shown, answer=None):
    """(buyurtma_id, xato_matni) qaytaradi."""
    s = next((s for s in services() if s["id"] == sid), None)
    mult = multiplier()
    if not s or mult is None:
        return None, "Xizmat hozir mavjud emas."
    link = (link or "").strip()
    if not 3 <= len(link) <= 500 or any(ch.isspace() for ch in link):
        return None, "Havola yoki username noto‘g‘ri."
    extra = {}
    if s["type"] == "custom comments":
        lines = [x.strip() for x in (comments or "").splitlines() if x.strip()]
        quantity, extra = len(lines), {"comments": "\n".join(lines)}
    elif s["type"] == "package":
        quantity = 1
    else:
        extra = {"quantity": quantity}
    if s["type"] == "poll":
        if not answer or not 1 <= answer <= 20:
            return None, "Javob variantining raqamini kiriting."
        extra["answer_number"] = answer
    if s["type"] != "package" and not (quantity and s["min"] <= quantity <= s["max"]):
        return None, f"Miqdor {s['min']} dan {s['max']} gacha bo‘lishi kerak."
    total = price(s, quantity, mult)
    if shown is not None and str(total) != shown:   # API orqali: shown=None
        return None, "Narx o‘zgardi, qaytadan tanlang."
    if not q("UPDATE users SET balance=balance-? WHERE id=? AND balance>=?", (total, uid, total)):
        return None, "Balans yetarli emas."
    oid = q("INSERT INTO smm_orders(user_id,service,name,net,link,quantity,price,cost,status,created) VALUES(?,?,?,?,?,?,?,?,'unknown',?)",
            (uid, sid, s["name"], s["net"], link, quantity, total, cost(s, quantity, mult), int(time.time())))
    r = panel_api("add", service=sid, link=link, **extra)
    if isinstance(r, dict) and r.get("order"):
        q("UPDATE smm_orders SET ext=?, status='wait' WHERE id=?", (str(r["order"]), oid))
        return oid, None
    if isinstance(r, dict) and r.get("error"):
        q("UPDATE smm_orders SET status='cancel' WHERE id=?", (oid,))
        q("UPDATE users SET balance=balance+? WHERE id=?", (total, uid))
        log.error("SMM xarid xatosi: user=%s xizmat=%s xato=%s", uid, sid, r["error"])
        return None, "Buyurtma qabul qilinmadi, pul qaytarildi."
    # Javob kelmadi: buyurtma panelga yetgan bo'lishi mumkin, pulni avtomatik qaytarmaymiz
    log.error("SMM javobsiz: buyurtma=%s user=%s javob=%s", oid, uid, r)
    q("INSERT INTO tickets(user_id,subject,body,created) VALUES(?,?,?,?)",
      (uid, f"SMM buyurtma #{oid} tekshirilsin", f"Panel javob bermadi. Summa: {total} so‘m. Panelda yo‘q bo‘lsa, balansga qaytaring.", int(time.time())))
    return None, "Panel javob bermadi. Buyurtma admin tomonidan tekshiriladi."


def panel_check(o):
    r = panel_api("status", order=o["ext"])
    if not isinstance(r, dict) or not r.get("status"):
        return
    state = str(r["status"]).strip().lower()
    if state == "completed":
        if q("UPDATE smm_orders SET status='done' WHERE id=? AND status='wait'", (o["id"],)):
            note(o["user_id"], f"SMM buyurtma #{o['id']} bajarildi.")
        return
    if state in ("canceled", "cancelled", "refunded"):
        status, back = "cancel", o["price"]
    elif state == "partial":
        try:
            left = max(0, min(float(r["remains"]), o["quantity"]))
        except (KeyError, TypeError, ValueError):
            return
        status, back = "partial", int(o["price"] * left / o["quantity"])
        q("UPDATE smm_orders SET remains=? WHERE id=? AND status='wait'", (int(left), o["id"]))
    else:
        return
    if q("UPDATE smm_orders SET status=? WHERE id=? AND status='wait'", (status, o["id"])):
        q("UPDATE users SET balance=balance+? WHERE id=?", (back, o["user_id"]))
        note(o["user_id"], f"SMM buyurtma #{o['id']}: {back} so‘m balansga qaytarildi.")


def check_all():
    for o in q("SELECT * FROM smm_orders WHERE status='wait' ORDER BY RANDOM() LIMIT 25"):
        panel_check(o)


# ======================================================================
#  RAQAM NARXI VA BUYURTMA
# ======================================================================

def sale(cost, net):
    pct = float(setting("tg_markup" if net == "tg" else "other_markup"))
    price = cost * (1 + pct / 100)
    u = g.get("user")
    if u and u["plan_until"] > time.time():
        price = max(cost, price * (1 - plans()[u["plan"]][2] / 100))
    return int(math.ceil(round(price, 4) / 10) * 10)

def refund(o):
    if q("UPDATE orders SET status='cancel' WHERE id=? AND status='wait'", (o["id"],)):
        q("UPDATE users SET balance=balance+? WHERE id=?", (o["price"], o["user_id"]))
        note(o["user_id"], f"Buyurtma bekor qilindi, {o['price']} so‘m qaytarildi.")

def num_check(o, cancel=False):
    tg = o["net"] == "tg"
    r = numapi_api("getsms", hash=o["hash"]) if tg else numapi_api("net_getsms", order_id=o["ext"])
    if r is None or "retry_after" in r: return
    if r.get("phone"): q("UPDATE orders SET phone=? WHERE id=?", (r["phone"], o["id"]))
    if r.get("sms"):
        if q("UPDATE orders SET status='done',code=?,password=? WHERE id=? AND status='wait'", (str(r["sms"]), r.get("password") or "", o["id"])) :
            note(o["user_id"], f"{o['phone'] or r.get('phone', '')} raqamiga kod keldi: {r['sms']}")
            if not tg: numapi_api("net_finish", order_id=o["ext"])
        return
    late = time.time() - o["created"] >= 7200
    if tg:
        if late: refund(o)
        return
    if (numapi_api("net_order", order_id=o["ext"]) or {}).get("state") == "cancelled":
        refund(o)
    elif late or cancel:
        x = numapi_api("net_cancel", order_id=o["ext"])
        if ok(x) and x.get("refunded"): refund(o)

def worker():
    while True:
        try:
            backup()
            for o in q("SELECT * FROM orders WHERE status='wait' ORDER BY RANDOM() LIMIT 25"):
                num_check(o)
            check_all()
        except Exception as e:
            log.exception("Fon tekshiruvida xato: %s", e)
        time.sleep(60)

def num_purchase(net, c, shown=None):
    price, uid = sale(float(c["price"]), net), g.user["id"]
    if shown is not None and str(price) != shown: return None, "Narx o‘zgardi, qaytadan tanlang."
    if not q("UPDATE users SET balance=balance-? WHERE id=? AND balance>=?", (price, uid, price)):
        return None, "Balans yetarli emas."
    r = numapi_api("getnum", code=c["code"], max_price=c["price"]) if net == "tg" else numapi_api("net_getnum", network=net, country=c["code"], max_price=c["price"])
    if not r or r.get("status") == "error" or not r.get("order_id"):
        q("UPDATE users SET balance=balance+? WHERE id=?", (price, uid))
        log.error("Xarid xatosi: user=%s net=%s javob=%s", uid, net, r)
        return None, "Raqam olinmadi, pul qaytarildi."
    return q("INSERT INTO orders(user_id,ext,hash,net,country,phone,price,cost,status,created) VALUES(?,?,?,?,?,?,?,?,'wait',?)",
             (uid, str(r["order_id"]), r.get("hash", ""), net, c["name"], r.get("phone", ""), price, float(r.get("price") or c["price"]), int(time.time()))), None


# ======================================================================
#  SAYT ASOSI
# ======================================================================

init()
app = Flask(__name__, static_folder=None)


@app.route("/static/style.css")
def style_css():
    return Response(CSS, mimetype="text/css", headers={"Cache-Control": "public, max-age=300"})


app.jinja_env.filters["iso"] = iso


app.config.update(MAX_CONTENT_LENGTH=5 * 1024 * 1024, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SECURE=os.getenv("HTTPS") == "1",
                  PERMANENT_SESSION_LIFETIME=7 * 86400)
if os.getenv("BEHIND_PROXY") == "1":
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.secret_key = setting("secret")

@app.errorhandler(400)
@app.errorhandler(413)
def bad(e):
    flash("Rasm 5 MB dan katta." if e.code == 413 else "Sahifa eskirgan, qayta urinib ko‘ring.")
    return redirect("/orders" if request.path.startswith("/orders/") else request.path)

@app.after_request
def secure_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if "uid" in session:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(500)
def crash(e):
    log.error("Server xatosi: %s %s", request.method, request.path, exc_info=getattr(e, "original_exception", e))
    return "Serverda xato yuz berdi. Birozdan keyin qayta urinib ko‘ring.", 500


@app.before_request
def before():
    session.setdefault("csrf", secrets.token_hex(16))
    if request.path not in ("/api", "/api/v2") and request.method == "POST" and request.form.get("csrf") != session["csrf"]: abort(400)
    g.user = q("SELECT * FROM users WHERE id=?", (session.get("uid"),), True)
    if g.user and session.get("v") != g.user["pw"][-12:]:
        session.clear()
        session["csrf"] = secrets.token_hex(16)
        g.user = None
    if g.user and g.user["blocked"]:
        session.clear()
        return "Siz bloklangansiz", 403

@app.context_processor
def ctx(): return dict(unread=q("SELECT COUNT(*) n FROM notes WHERE user_id=? AND seen=0", (g.user["id"],), True)["n"] if g.get("user") else 0, user=g.get("user"), price=sale, now=time.time())

def login_required(f):
    @wraps(f)
    def w(*a, **k): return f(*a, **k) if g.user else redirect("/login")
    return w

def back(msg, to=None):
    flash(msg)
    return redirect(to or request.path)


# ======================================================================
#  KIRISH / RO'YXATDAN O'TISH
# ======================================================================

auth_fails = {}
signups = {}

@app.route("/login", methods=["GET", "POST"])
@app.route("/register", methods=["GET", "POST"])
def auth():
    reg = request.path == "/register"
    if request.method == "POST":
        f, ip = request.form, request.remote_addr
        login, pw = f["login"].strip().lower(), f["pw"]
        if reg:
            recent = [t for t in signups.get(ip, []) if time.time() - t < 3600]
            if len(recent) >= 5:
                return back("Bu manzildan juda ko‘p hisob ochildi. Keyinroq urinib ko‘ring.")
            signups[ip] = recent + [time.time()]
            if len(pw) < 8 or len(login) < 3: return back("Login kamida 3, parol kamida 8 belgi bo‘lsin.")
            if pw != f["pw2"]: return back("Parollar bir xil emas.")
            try: uid = q("INSERT INTO users(login,name,phone,tg,pw) VALUES(?,?,?,?,?)", (login, f["name"], f["phone"], f["tg"], generate_password_hash(pw)))
            except sqlite3.IntegrityError: return back("Bu login band.")
        else:
            n, t = auth_fails.get(ip, (0, 0))
            if n >= 5 and time.time() - t < 300: return back("Juda ko‘p urinish. 5 daqiqa kuting.")
            u = q("SELECT * FROM users WHERE login=?", (login,), True)
            if not u or not check_password_hash(u["pw"], pw):
                auth_fails[ip] = (n + 1 if time.time() - t < 300 else 1, time.time())
                log.warning("Xato kirish: login=%s ip=%s", login[:40], ip)
                return back("Login yoki parol xato.")
            auth_fails.pop(ip, None)
            uid = u["id"]
        session.clear()
        session.permanent = True
        session["uid"] = uid
        u = q("SELECT admin,pw FROM users WHERE id=?", (uid,), True)
        session["v"] = u["pw"][-12:]
        return redirect("/admin" if u["admin"] else "/")
    return render_template("auth.html", reg=reg)

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


# ======================================================================
#  FOYDALANUVCHI SAHIFALARI
# ======================================================================

@app.route("/")
def home():
    if not g.user: return render_template("landing.html", rows=countries("tg")[:6])
    return render_template("home.html", recent=q("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 5", (g.user["id"],)), plan=plans()[g.user["plan"]][0] if g.user["plan_until"] > time.time() else "yo‘q", count=q("SELECT COUNT(*) n FROM orders WHERE user_id=?", (g.user["id"],), True)["n"])

@app.route("/buy", methods=["GET", "POST"])
@login_required
def buy():
    nets = numapi_networks()
    net = request.args.get("net", "tg")
    if net not in dict(nets): net = "tg"
    rows = countries(net)
    if request.method == "POST":
        c = next((c for c in rows if str(c["code"]) == request.form["code"]), None)
        if not c: return back("Bu davlatda raqam qolmadi.", request.full_path)
        _, err = num_purchase(net, c, request.form["shown"])
        if err: return back(err, "/topup" if "Balans" in err else request.full_path)
        return back("Raqam olindi.", "/orders")
    return render_template("buy.html", nets=nets, net=net, rows=rows)

@app.route("/orders")
@app.route("/orders/<int:oid>", methods=["POST"])
@login_required
def orders(oid=None):
    if oid:
        o = q("SELECT * FROM orders WHERE id=? AND user_id=? AND status='wait'", (oid, g.user["id"]), True)
        if o: num_check(o, "cancel" in request.form)
        return redirect("/orders")
    return render_template("orders.html", rows=q("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC", (g.user["id"],)))

@app.route("/topup", methods=["GET", "POST"])
@login_required
def topup():
    if request.method == "POST":
        f, s = request.files.get("file"), request.form.get("sum", type=int)
        ext = (f.filename.rsplit(".", 1)[-1].lower() if f else "")
        head = f.stream.read(12) if f else b""
        if not s or not 1000 <= s <= 10_000_000 or ext not in ("jpg", "jpeg", "png", "webp") or not (head[:3] == b"\xff\xd8\xff" or head[:4] == b"\x89PNG" or head[8:] == b"WEBP"):
            return back("Summa yoki rasm noto‘g‘ri.")
        f.stream.seek(0)
        name = f"{uuid.uuid4().hex}.{ext}"
        f.save(f"{UPLOADS}/{name}")
        q("INSERT INTO topups(user_id,sum,file,status,created) VALUES(?,?,?,'wait',?)", (g.user["id"], s, name, int(time.time())))
        return back("Chek yuborildi. Admin tasdiqlashini kuting.")
    return render_template("topup.html", card=setting("card"), owner=setting("owner"), rows=q("SELECT * FROM topups WHERE user_id=? ORDER BY id DESC LIMIT 20", (g.user["id"],)))

@app.route("/plans", methods=["GET", "POST"])
@login_required
def tariffs():
    if request.method == "POST":
        i = request.form.get("plan", type=int)
        if i not in plans(): abort(400)
        now = int(time.time())
        done = q("UPDATE users SET balance=balance-?, plan=?, plan_until=? WHERE id=? AND balance>=? AND plan_until<?",
                 (plans()[i][1], i, now + 30 * 86400, g.user["id"], plans()[i][1], now))
        return back("Tarif yoqildi." if done else "Balans yetarli emas yoki tarif faol.")
    return render_template("plans.html", plans=plans())

@app.route("/support", methods=["GET", "POST"])
@login_required
def support():
    if request.method == "POST":
        q("INSERT INTO tickets(user_id,subject,body,created) VALUES(?,?,?,?)", (g.user["id"], request.form["subject"][:100], request.form["body"][:3000], int(time.time())))
        return back("Murojaat yuborildi.")
    return render_template("support.html", rows=q("SELECT * FROM tickets WHERE user_id=? ORDER BY id DESC", (g.user["id"],)))

@app.route("/notes")
@login_required
def notes():
    rows = q("SELECT * FROM notes WHERE user_id=? ORDER BY id DESC LIMIT 50", (g.user["id"],))
    q("UPDATE notes SET seen=1 WHERE user_id=?", (g.user["id"],))
    return render_template("notes.html", rows=rows)

@app.route("/docs")
@login_required
def docs(): return render_template("docs.html")

@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        f, i, do = request.form, g.user["id"], request.form.get("do")
        if do == "info":
            q("UPDATE users SET name=?,phone=?,tg=? WHERE id=?", (f["name"], f["phone"], f["tg"], i))
        elif do == "pw":
            if not check_password_hash(g.user["pw"], f["old"]) or len(f["new"]) < 8 or f["new"] != f["new2"]:
                return back("Parol xato, qisqa yoki mos emas.")
            h = generate_password_hash(f["new"])
            q("UPDATE users SET pw=? WHERE id=?", (h, i))
            session["v"] = h[-12:]
        elif do in ("key", "delkey"):
            q("UPDATE users SET apikey=? WHERE id=?", (secrets.token_hex(24) if do == "key" else "", i))
        elif do in ("smmkey", "delsmmkey"):
            q("UPDATE users SET smmkey=? WHERE id=?", (secrets.token_hex(24) if do == "smmkey" else "", i))
        elif do == "ip":
            ips = [x.strip() for x in f["ips"].split(",") if x.strip()][:5]
            q("UPDATE users SET ips=?,iplock=? WHERE id=?", (",".join(ips), int("iplock" in f), i))
        return back("Saqlandi.")
    return render_template("profile.html")


# ======================================================================
#  ADMIN PANEL
# ======================================================================

PER_PAGE = 30


def admin_only(f):
    @wraps(f)
    @login_required
    def w(*a, **k):
        if not (g.user["admin"] or (session.get("tgadmin") and g.user["tgid"] in ADMIN_IDS)):
            abort(403)
        return f(*a, **k)
    return w


def paged(sql, where, args, order):
    page = max(1, request.args.get("page", 1, type=int))
    cond = " WHERE " + " AND ".join(where) if where else ""
    rows = q(f"{sql}{cond} ORDER BY {order} LIMIT ? OFFSET ?", (*args, PER_PAGE + 1, (page - 1) * PER_PAGE))
    return rows[:PER_PAGE], page, len(rows) > PER_PAGE


def daily_sales(days=14):
    """Oxirgi kunlar savdosi (Toshkent vaqti, UTC+5)"""
    now = int(time.time()) + 18000
    rows = q("SELECT (created+18000)/86400 d, SUM(price) s, SUM(price-cost) p FROM orders "
             "WHERE status='done' GROUP BY d")
    data = {r["d"]: r for r in rows}
    out = []
    for d in range(now // 86400 - days + 1, now // 86400 + 1):
        r = data.get(d)
        out.append({"day": time.strftime("%d.%m", time.gmtime(d * 86400)),
                    "sum": r["s"] if r else 0, "profit": int(r["p"]) if r else 0})
    return out


@app.route("/receipt/<name>")
@admin_only
def receipt(name):
    return send_from_directory(UPLOADS, name)


@app.route("/admin")
@admin_only
def admin():
    def one(sql):
        return q(sql, one=True)[0]
    r = numapi_api("balance")
    stats = [
        ("Foydalanuvchilar", one("SELECT COUNT(*) FROM users WHERE admin=0")),
        ("Kutilayotgan cheklar", one("SELECT COUNT(*) FROM topups WHERE status='wait'")),
        ("Javobsiz murojaatlar", one("SELECT COUNT(*) FROM tickets WHERE reply IS NULL")),
        ("Savdo, so‘m", one("SELECT COALESCE(SUM(price),0) FROM orders WHERE status='done'")),
        ("Foyda, so‘m", int(one("SELECT COALESCE(SUM(price-cost),0) FROM orders WHERE status='done'"))),
        ("API balans, so‘m", r.get("balance") if ok(r) else "Ulanmadi"),
    ]
    chart = daily_sales()
    return render_template("admin/home.html", stats=stats, chart=chart,
                           top=max(c["sum"] for c in chart) or 1)


@app.route("/admin/receipts", methods=["GET", "POST"])
@admin_only
def admin_receipts():
    if request.method == "POST":
        i, act = request.form.get("id", type=int), request.form.get("act")
        t = q("SELECT * FROM topups WHERE id=?", (i,), True)
        if act in ("done", "rejected") and t and q("UPDATE topups SET status=? WHERE id=? AND status='wait'", (act, i)):
            if act == "done":
                q("UPDATE users SET balance=balance+? WHERE id=?", (t["sum"], t["user_id"]))
            note(t["user_id"], f"{t['sum']} so‘mlik chek: " + ("tasdiqlandi." if act == "done" else "rad etildi."))
        return back("Saqlandi.", request.full_path)
    status = request.args.get("status", "wait")
    rows, page, more = paged("SELECT t.*, u.login FROM topups t JOIN users u ON u.id=t.user_id",
                             ["t.status=?"], [status], "t.id DESC")
    return render_template("admin/receipts.html", rows=rows, page=page, more=more, status=status)


@app.route("/admin/users")
@admin_only
def admin_users():
    text = request.args.get("q", "").strip()
    where, args = ["admin=0"], []
    if text:
        where.append("(login LIKE ? OR phone LIKE ? OR name LIKE ?)")
        args = [f"%{text}%"] * 3
    rows, page, more = paged("SELECT * FROM users", where, args, "id DESC")
    return render_template("admin/users.html", rows=rows, page=page, more=more, text=text)


@app.route("/admin/users/<int:uid>", methods=["GET", "POST"])
@admin_only
def admin_user(uid):
    u = q("SELECT * FROM users WHERE id=? AND admin=0", (uid,), True)
    if not u:
        abort(404)
    if request.method == "POST":
        f, do = request.form, request.form.get("do")
        if do == "balance":
            amount = f.get("sum", type=int)
            if not amount or not q("UPDATE users SET balance=balance+? WHERE id=? AND balance+?>=0", (amount, uid, amount)):
                return back("Summa noto‘g‘ri yoki balans manfiy bo‘lib qoladi.")
            log.info("Admin balans o'zgartirdi: user=%s summa=%s", uid, amount)
            note(uid, f"Admin balansingizni o‘zgartirdi: {amount:+} so‘m.")
        elif do == "block":
            q("UPDATE users SET blocked=1-blocked WHERE id=?", (uid,))
        elif do == "password":
            if len(f.get("pw", "")) < 8:
                return back("Parol kamida 8 belgi bo‘lsin.")
            q("UPDATE users SET pw=? WHERE id=?", (generate_password_hash(f["pw"]), uid))
        return back("Saqlandi.")
    return render_template("admin/user.html", u=u,
                           orders=q("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 30", (uid,)),
                           topups=q("SELECT * FROM topups WHERE user_id=? ORDER BY id DESC LIMIT 30", (uid,)))


@app.route("/admin/orders")
@admin_only
def admin_orders():
    status, net = request.args.get("status", ""), request.args.get("net", "")
    where, args = [], []
    for column, value in (("o.status", status), ("o.net", net)):
        if value:
            where.append(column + "=?")
            args.append(value)
    rows, page, more = paged("SELECT o.*, u.login FROM orders o JOIN users u ON u.id=o.user_id",
                             where, args, "o.id DESC")
    return render_template("admin/orders.html", rows=rows, page=page, more=more, status=status, net=net,
                           nets=q("SELECT DISTINCT net FROM orders"))


@app.route("/admin/tickets", methods=["GET", "POST"])
@admin_only
def admin_tickets():
    if request.method == "POST":
        f = request.form
        if f.get("do") == "all":
            for u in q("SELECT id FROM users WHERE admin=0"):
                note(u["id"], f["text"][:1000])
        else:
            t = q("SELECT user_id FROM tickets WHERE id=?", (f.get("id", type=int),), True)
            if t:
                q("UPDATE tickets SET reply=? WHERE id=?", (f["reply"], f.get("id", type=int)))
                note(t["user_id"], "Murojaatingizga javob berildi.")
        return back("Yuborildi.")
    return render_template("admin/tickets.html", rows=q(
        "SELECT t.*, u.login FROM tickets t JOIN users u ON u.id=t.user_id ORDER BY reply IS NOT NULL, t.id DESC LIMIT 100"))


@app.route("/admin/settings", methods=["GET", "POST"])
@admin_only
def admin_settings():
    keys = ["tg_markup", "other_markup", "smm_markup", "card", "owner"] + [f"{k}{i}" for i in (1, 2, 3) for k in ("price", "pct")]
    if request.method == "POST":
        values = {k: request.form.get(k, "").strip() for k in keys}
        try:
            for k, v in values.items():
                if k in ("card", "owner"):
                    continue
                top = 10_000_000 if k.startswith("price") else 1_000_000_000
                if not 0 <= float(v) <= top or (k.startswith("price") and not v.isdigit()):
                    raise ValueError
        except ValueError:
            return back("Qiymat noto‘g‘ri. Faqat 0 yoki undan katta son kiriting (masalan: 1500).")
        for k, v in values.items():
            q("UPDATE settings SET v=? WHERE k=?", (v, k))
        return back("Saqlandi.")
    return render_template("admin/settings.html", s={k: setting(k) for k in keys}, plans=plans())


# ======================================================================
#  RAQAM API (/api)
# ======================================================================

numhttp_hits = {}

@app.route("/api", methods=["GET", "POST"])
def public_api():
    v = request.values
    def err(m, code=400): return {"status": "error", "error": m}, code
    key = request.headers.get("X-API-Key") or v.get("key")
    u = q("SELECT * FROM users WHERE apikey=? AND blocked=0", (key,), True) if key else None
    if not u: return err("Kalit noto‘g‘ri", 401)
    recent = [t for t in numhttp_hits.get(u["id"], []) if time.time() - t < 60]
    if len(recent) >= 60: return err("So‘rovlar ko‘p", 429)
    numhttp_hits[u["id"]] = recent + [time.time()]
    g.user, act, ip = u, v.get("action"), request.remote_addr
    if u["iplock"]:
        ips = [x for x in u["ips"].split(",") if x]
        if not ips and act == "getnum":
            q("UPDATE users SET ips=? WHERE id=?", (ip, u["id"]))
        elif ips and ip not in ips: return err("IP ruxsat etilmagan", 403)
    if act == "balance": return {"status": "ok", "balance": u["balance"], "currency": "UZS"}
    if act == "networks": return {"status": "ok", "networks": [{"code": c, "name": n} for c, n in numapi_networks()]}
    net = v.get("network", "tg")
    if act in ("countries", "getnum"):
        if net not in dict(numapi_networks()): return err("Tarmoq topilmadi")
        rows = countries(net)
        if act == "countries":
            return {"status": "ok", "countries": [{"code": c["code"], "name": c["name"], "stock": c["stock"], "price": sale(float(c["price"]), net)} for c in rows]}
        c = next((c for c in rows if str(c["code"]) == v.get("code")), None)
        if not c: return err("Raqam yo‘q")
        limit = v.get("max_price", type=float)
        if limit is not None and sale(float(c["price"]), net) > limit: return err("Narx max_price dan yuqori")
        oid, e = num_purchase(net, c)
        if e: return err(e)
        o = q("SELECT * FROM orders WHERE id=?", (oid,), True)
        return {"status": "ok", "order_id": oid, "phone": o["phone"], "price": o["price"]}
    if act in ("getsms", "cancel"):
        sql = "SELECT * FROM orders WHERE id=? AND user_id=?"
        args = (v.get("order_id", type=int), u["id"])
        o = q(sql, args, True)
        if not o: return err("Buyurtma topilmadi", 404)
        if act == "cancel" and o["net"] == "tg": return err("Telegram raqami bekor qilinmaydi")
        if o["status"] == "wait": num_check(o, act == "cancel")
        o = q(sql, args, True)
        return {"status": "ok", "state": o["status"], "phone": o["phone"], "sms": o["code"], "password": o["password"]}
    return err("Noma’lum action")


# ======================================================================
#  SMM SAHIFALARI
# ======================================================================

@app.route("/services")
@login_required
def service_menu():
    return render_template("services.html")


@app.route("/smm", methods=["GET", "POST"])
@login_required
def smm_page():
    if request.method == "POST":
        f = request.form
        _, err = panel_purchase(g.user["id"], f.get("service"), f.get("link"), f.get("quantity", type=int),
                              f.get("comments"), f.get("shown", ""), f.get("answer", type=int))
        if err:
            return back(err, "/topup" if "Balans" in err else request.full_path)
        return back("Buyurtma qabul qilindi.", "/smm/orders")
    nets, mult = panel_networks(), multiplier()
    net = next((n for n in nets if n["code"] == request.args.get("net")), None)
    cats = panel_groups(net["code"]) if net else []
    cat = next((c for c in cats if c["code"] == request.args.get("cat")), None)
    if len(cats) == 1:          # bitta bo‘lim bo‘lsa, menyusiz to‘g‘ridan-to‘g‘ri xizmatlar
        cat = cats[0]
    groups = {}
    if cat and mult is not None:
        for s in services():
            if s["net"] == net["code"] and s["group"] == cat["code"]:
                unit = price(s, 1000, mult)
                groups.setdefault(s["category"] or net["name"], []).append(dict(s, unit=unit, mult=mult))
    return render_template("smm.html", nets=nets if mult is not None else [], net=net, groups=groups, cats=cats, cat=cat,
                           markup=float(setting("smm_markup")))


@app.route("/smm/orders")
@app.route("/smm/orders/<int:oid>", methods=["POST"])
@login_required
def smm_orders(oid=None):
    if oid:
        o = q("SELECT * FROM smm_orders WHERE id=? AND user_id=? AND status='wait'", (oid, g.user["id"]), True)
        if o:
            panel_check(o)
        return redirect("/smm/orders")
    return render_template("smm_orders.html", rows=q("SELECT * FROM smm_orders WHERE user_id=? ORDER BY id DESC LIMIT 100", (g.user["id"],)))


# ======================================================================
#  SMM API (/api/v2)
# ======================================================================

smmhttp_hits = {}
STATES = {"wait": "In progress", "done": "Completed", "cancel": "Canceled", "partial": "Partial", "unknown": "Pending"}


def order_info(o):
    charge = {"cancel": 0, "partial": o["price"] - int(o["price"] * o["remains"] / o["quantity"])}.get(o["status"], o["price"])
    info = {"status": STATES[o["status"]], "charge": str(charge), "currency": "UZS"}
    if o["status"] in ("done", "partial"):
        info["remains"] = str(o["remains"])
    return info


@app.route("/api/v2", methods=["GET", "POST"])
def smm_api():
    v = request.values

    def err(message, code=200):
        return jsonify({"error": message}), code

    key = v.get("key")
    u = q("SELECT * FROM users WHERE smmkey=? AND blocked=0", (key,), True) if key else None
    if not u:
        return err("Kalit noto‘g‘ri", 401)
    recent = [t for t in smmhttp_hits.get(u["id"], []) if time.time() - t < 60]
    if len(recent) >= 60:
        return err("So‘rovlar ko‘p", 429)
    smmhttp_hits[u["id"]] = recent + [time.time()]
    ips = [x for x in u["ips"].split(",") if x]
    if u["iplock"] and ips and request.remote_addr not in ips:
        return err("IP ruxsat etilmagan", 403)
    action = v.get("action")

    if action == "balance":
        return jsonify({"balance": str(u["balance"]), "currency": "UZS"})

    if action == "services":
        mult = multiplier()
        if mult is None:
            return err("Xizmatlar vaqtincha mavjud emas")
        markup = 1 + float(setting("smm_markup")) / 100
        return jsonify([{"service": int(s["id"]) if s["id"].isdigit() else s["id"], "name": s["name"],
                         "type": s["type"].title(), "category": s["category"],
                         "rate": str(round(s["rate"] * mult * markup, 4)),
                         "min": str(s["min"]), "max": str(s["max"])} for s in services()])

    if action == "add":
        oid, problem = panel_purchase(u["id"], v.get("service"), v.get("link"), v.get("quantity", type=int),
                                    v.get("comments"), None, v.get("answer_number", type=int))
        return err(problem) if problem else jsonify({"order": oid})

    if action == "status":
        def find(number):
            return q("SELECT * FROM smm_orders WHERE id=? AND user_id=?", (number, u["id"]), True)

        if v.get("orders"):
            out = {}
            for number in v["orders"].split(",")[:100]:
                o = find(number.strip())
                out[number.strip()] = order_info(o) if o else {"error": "Buyurtma topilmadi"}
            return jsonify(out)
        o = find(v.get("order"))
        if not o:
            return err("Buyurtma topilmadi")
        if o["status"] == "wait":
            panel_check(o)
            o = find(o["id"])
        return jsonify(order_info(o))

    return err("Noma’lum action")


# ======================================================================
#  AI YORDAMCHI
# ======================================================================

# Birinchi model limiti tugasa, keyingisi ishlatiladi
MODELS = os.getenv("GROQ_MODELS", "openai/gpt-oss-20b,openai/gpt-oss-120b").split(",")
DAILY = int(os.getenv("AI_DAILY", "10"))     # bitta foydalanuvchiga kuniga
ai_hits = {}

PROMPT = """Sen RoyalSms saytining yordamchisisan. Foydalanuvchi qaysi tilda yozsa, shu tilda javob ber (odatda o‘zbekcha).
Javob qisqa va oddiy bo‘lsin (ko‘pi bilan 5-6 gap), markdown, jadval va yulduzcha ishlatma.
Faqat sayt haqidagi savollarga javob ber. Bilmagan narsangni o‘ylab topma, aniq narx aytma: narx xizmat sahifasida ko‘rinadi.
Buyurtma, pul yoki balansga oid muammoni o‘zing hal qila olmaysan: «Murojaat» sahifasiga yo‘naltir.
Parol, karta ma’lumoti yoki API kalitni hech qachon so‘rama.

SAYT QO‘LLANMASI:
- Virtual raqam: menyuda Xizmatlar → Virtual raqam → tarmoq → davlat → Sotib olish. Kod «Buyurtmalar» sahifasida, «Kodni olish» tugmasi bilan keladi.
- Telegram raqami bekor qilinmaydi. Boshqa tarmoq raqamini kod kelmagan bo‘lsa bekor qilish mumkin. 2 soat ichida kod kelmasa, pul balansga qaytadi.
- SMM nakrutka: Xizmatlar → SMM → tarmoq → bo‘lim → xizmat → havola va miqdor → Buyurtma berish. Holati «SMM buyurtmalarim»da. Bekor bo‘lsa pul qaytadi, qisman bajarilsa qolgan qismi qaytadi. Profil/kanal ochiq bo‘lishi kerak.
- Balans to‘ldirish: «Hisobni to‘ldirish» → ko‘rsatilgan kartaga pul o‘tkazish → summa va chek rasmini yuborish → admin tasdiqlaydi.
- Profil: ism, parol, IP cheklovi va ikkita API kalit: virtual raqam uchun /api, SMM uchun /api/v2. Qo‘llanma «API» sahifasida.
- Tariflar (30 kun, faqat raqam narxiga chegirma): {plans}"""


def reply(history):
    plan_text = "; ".join(f"{n}: {p} so‘m, -{d}%" for n, p, d in plans().values())
    messages = [{"role": "system", "content": PROMPT.replace("{plans}", plan_text)}] + history
    for model in MODELS:
        body = {"model": model.strip(), "messages": messages, "max_completion_tokens": 1000, "temperature": 0.3}
        if "gpt-oss" in model:
            body.update(reasoning_effort="low", include_reasoning=False)
        try:
            r = requests.post("https://api.groq.com/openai/v1/chat/completions", json=body, timeout=30,
                              headers={"Authorization": "Bearer " + os.getenv("GROQ_API_KEY", "")})
            text = r.json()["choices"][0]["message"]["content"]
            if text:
                return text.strip()
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
            pass
        log.warning("Groq javob bermadi: model=%s", model)
    return None


@app.route("/assistant", methods=["POST"])
def assistant():
    if not g.user:
        return {"answer": "Savol berish uchun avval hisobingizga kiring."}
    if not os.getenv("GROQ_API_KEY"):
        return {"answer": "Yordamchi hali sozlanmagan."}
    now = time.time()
    used = [t for t in ai_hits.get(g.user["id"], []) if now - t < 86400]
    if len(used) >= DAILY:
        return {"answer": "Bugungi savollar limiti tugadi. «Murojaat» sahifasiga yozing."}
    if len([t for t in used if now - t < 60]) >= 4:
        return {"answer": "Biroz sekinroq 🙂 Bir daqiqadan keyin qayta yozing."}
    try:
        history = [{"role": m["role"], "content": str(m["content"])[:500]}
                   for m in json.loads(request.form["history"])[-5:] if m["role"] in ("user", "assistant")]
    except (ValueError, KeyError, TypeError):
        history = []
    if not history or history[-1]["role"] != "user":
        return {"answer": "Savolingizni yozing."}
    ai_hits[g.user["id"]] = used + [now]
    return {"answer": reply(history) or "Yordamchi hozir band. Birozdan keyin urinib ko‘ring yoki «Murojaat»ga yozing."}


# ======================================================================
#  TELEGRAM MINI APP
# ======================================================================

PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<body style="background:#0a0e18;color:#fff;font:16px sans-serif;text-align:center;padding:40px 20px"><p id="m">Yuklanmoqda…</p>
<form id="f" method="post" action="/tg/auth"><input type="hidden" name="csrf" value="{{session.csrf}}"><input type="hidden" name="data"></form>
<script>const t=window.Telegram&&Telegram.WebApp;if(t&&t.initData){t.ready();t.expand();f.data.value=t.initData;f.submit()}else m.textContent='Bu sahifani Telegram bot ichidan oching.'</script>"""


def verify(init_data, token):
    """Telegram imzosini tekshiradi, to'g'ri bo'lsa foydalanuvchi ID sini qaytaradi."""
    data = dict(parse_qsl(init_data, keep_blank_values=True))
    given = data.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    if not token or not hmac.compare_digest(hmac.new(secret, check.encode(), hashlib.sha256).hexdigest(), given):
        return None
    try:
        if time.time() - int(data["auth_date"]) > 86400: return None
        return int(json.loads(data["user"])["id"])
    except (KeyError, ValueError, TypeError):
        return None


@app.route("/tg")
def tg_start():
    return render_template_string(PAGE)


@app.route("/tg/auth", methods=["POST"])
def tg_auth():
    tgid = verify(request.form.get("data", ""), os.getenv("BOT_TOKEN", ""))
    u = q("SELECT * FROM users WHERE tgid=?", (tgid,), True) if tgid else None
    if not u or u["tgv"] != u["pw"][-12:] or u["blocked"]:
        return "Avval botda /start bosib hisobingizga kiring.", 403
    session.clear()
    session.permanent = True
    session.update(uid=u["id"], v=u["pw"][-12:], tgapp=1, tgadmin=int(tgid in ADMIN_IDS))
    return redirect("/")


# ======================================================================
#  TELEGRAM BOT
# ======================================================================

TOKEN = os.getenv("BOT_TOKEN", "")
WEBAPP = os.getenv("WEBAPP_URL", "").rstrip("/")
MENU = [["📱 Virtual raqam", "🚀 SMM nakrutka"], ["📦 Buyurtmalar", "💳 To‘ldirish"],
        ["💰 Hisobim", "♛ Tariflar"], ["👤 Profil", "🔔 Xabarlar"], ["🎧 Murojaat", "✨ AI yordamchi"]]
state, bot_fails, locks = {}, {}, defaultdict(threading.Lock)


# ---------- Telegram ----------
def tg(method, **data):
    try:
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}", json=data, timeout=70).json()
        if not r.get("ok"): log.warning("Bot %s: %s", method, r.get("description"))
        return r
    except (requests.RequestException, ValueError) as e:
        log.warning("Bot %s: %s", method, type(e).__name__)   # tokenni logga yozmaymiz
        return {}


def esc(x): return html.escape(str(x))
def money(x): return f"{int(x):,}".replace(",", " ") + " so‘m"
def inline(rows): return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in r] for r in rows]}


def send(chat, text, rows=None, markup=None):
    data = {"chat_id": chat, "text": text[:4000], "parse_mode": "HTML", "disable_web_page_preview": True}
    if rows: data["reply_markup"] = inline(rows)
    elif markup: data["reply_markup"] = markup
    return tg("sendMessage", **data)


def show(chat, mid, text, rows=None):
    """Tugma bosilganda xabarni yangilaydi, aks holda yangisini yuboradi."""
    if mid:
        tg("editMessageText", chat_id=chat, message_id=mid, text=text[:4000], parse_mode="HTML",
           disable_web_page_preview=True, reply_markup=inline(rows or []))
    else:
        send(chat, text, rows)


# Adminlar faqat Telegram ID orqali aniqlanadi: .env dagi ADMIN_ID=111,222
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_ID", "").replace(" ", "").split(",") if x.isdigit()}


def main_menu(u):
    rows = [[{"text": t} for t in r] for r in MENU]
    if WEBAPP.startswith("https://"):
        rows.insert(0, [{"text": "🌐 Ilovani ochish"}])
    if u["tgid"] in ADMIN_IDS:
        rows.append([{"text": "🛠 Admin panel"}])
    return {"keyboard": rows, "resize_keyboard": True}


def pager(buttons, page, prefix, per=16, cols=2):
    page = max(0, min(page, (len(buttons) - 1) // per))
    part = buttons[page * per:(page + 1) * per]
    rows = [part[i:i + cols] for i in range(0, len(part), cols)]
    nav = ([("⬅️", f"{prefix}:{page - 1}")] if page else []) + ([("➡️", f"{prefix}:{page + 1}")] if (page + 1) * per < len(buttons) else [])
    return rows + ([nav] if nav else [])


# ---------- hisob ----------
def account(tgid):
    u = q("SELECT * FROM users WHERE tgid=?", (tgid,), True)
    if u and u["tgv"] != u["pw"][-12:]:        # parol o'zgargan: qayta kirish kerak
        q("UPDATE users SET tgid=NULL WHERE id=?", (u["id"],))
        return None
    return u


def link(tgid, uid):
    pw = q("SELECT pw FROM users WHERE id=?", (uid,), True)["pw"]
    last = q("SELECT COALESCE(MAX(id),0) m FROM notes", one=True)["m"]
    q("UPDATE users SET tgid=NULL WHERE tgid=?", (tgid,))
    q("UPDATE users SET tgid=?, tgv=?, tgnote=? WHERE id=?", (tgid, pw[-12:], last, uid))


def welcome(chat):
    send(chat, "Assalomu alaykum! <b>RoyalSms</b> botiga xush kelibsiz.\nSaytda hisobingiz bormi?",
         [[("🆕 Yangi hisob ochish", "new")], [("🔑 Hisobim bor, kirish", "login")]])


# ---------- virtual raqam ----------
EMOJI = {"telegram": "✈️", "instagram": "📸", "tiktok": "🎵", "whatsapp": "💬", "youtube": "▶️", "steam": "🎮", "facebook": "📘",
         "snapchat": "👻", "imo": "📹", "vkontakte": "🔵", "vk": "🔵", "microsoft": "🪟", "apple": "🍎", "openai": "🤖", "chatgpt": "🤖",
         "linkedin": "💼", "google": "🔎", "gmail": "📧", "twitter": "🐦", "discord": "🎧", "viber": "📞", "amazon": "📦", "netflix": "🎬",
         "tinder": "🔥", "telegramstars": "⭐", "telegrampremium": "💎", "telegramgift": "🎁", "twitterx": "🐦", "threads": "🧵",
         "twitch": "🟪", "spotify": "🎶", "likee": "💗", "boshqaxizmatlar": "📦", "yahoo": "🟣", "signal": "🔒", "wechat": "💚", "line": "🟢", "uber": "🚕", "paypal": "💳"}


def net_key(code, name):
    return "telegram" if code == "tg" else re.sub(r"[^a-z]", "", name.split("(")[0].lower())


def icon_id(code):
    row = q("SELECT v FROM settings WHERE k=?", ("icon_" + code,), True)
    return row["v"] if row else None


def grid(chat, mid, text, items, back):
    """Logotipli tugmalar 2 ustunda. items: (kod, nom, callback_data)."""
    def build(premium):
        buttons = []
        for code, name, data in items:
            key = net_key(code, name)
            icon = icon_id(key) if premium else None
            if icon:      # bot egasida Telegram Premium bo'lsa haqiqiy logo chiqadi
                buttons.append({"text": name, "callback_data": data, "icon_custom_emoji_id": icon})
            else:
                buttons.append({"text": f"{EMOJI.get(key, '📱')} {name}", "callback_data": data})
        rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
        return {"inline_keyboard": rows + [[{"text": "↩️ Orqaga", "callback_data": back}]]}

    data = {"chat_id": chat, "text": text, "parse_mode": "HTML"}
    if mid: data["message_id"] = mid
    method = "editMessageText" if mid else "sendMessage"
    if not tg(method, reply_markup=build(True), **data).get("ok"):
        tg(method, reply_markup=build(False), **data)     # logotip qabul qilinmasa oddiy emoji


def nets_view(chat, mid=None):
    grid(chat, mid, "✅ Marhamat, qaysi tarmoq uchun raqam xarid qilmoqchisiz?\n\n👇 Kerakli tarmoqni tanlang:",
         [(code, name, f"co:{code}:0") for code, name in numapi_networks()], "home")


def flag(c):
    code = iso(c)
    return "".join(chr(0x1F1E6 + ord(x) - ord("a")) for x in code) if code else "🌐"


def country_list(net):
    """Sotuvda bor davlatlar, API bergan tartibda."""
    countries(net)      # keshni yangilaydi
    rows = cache.get("c:" + net, (0, []))[1]
    return [c for c in rows if c.get("stock")]


def country_button(net, c):
    return (f"{flag(c)} {c['name']} — {money(sale(float(c['price']), net))} -|- {c['stock']} dona", f"pc:{net}:{c['code']}")


def countries_view(chat, mid, net, page=0, word="", sort=""):
    name = dict(numapi_networks()).get(net, net)
    rows = [c for c in country_list(net) if word.lower() in c["name"].lower()]
    state[chat] = ("find_country", net, word)
    if sort == "top":
        rows = sorted(rows, key=lambda c: -int(c["stock"]))[:10]
        title = f"📈 {esc(name)}: raqami eng ko‘p 10 davlat"
    elif sort == "cheap":
        rows = sorted(rows, key=lambda c: float(c["price"]))[:10]
        title = f"🏷 {esc(name)}: eng arzon 10 davlat"
    else:
        title = f"{esc(name)} — mavjud davlatlar ro‘yxati:\n<i>Qidirish uchun davlat nomini yozing.</i>"
    pages = max(1, (len(rows) + 9) // 10)
    page = max(0, min(page, pages - 1))
    body = [[country_button(net, c)] for c in rows[page * 10:(page + 1) * 10]]
    if sort:
        body.append([("📋 Barcha davlatlar", f"co:{net}:0")])
    else:
        nav = [("⬅️", f"co:{net}:{page - 1}")] if page else []
        nav.append((f"{page + 1}/{pages}", "noop"))
        if page + 1 < pages: nav.append(("➡️", f"co:{net}:{page + 1}"))
        body += [nav, [("📈 TOP 10 davlatlar", f"ct:{net}"), ("🏷 Arzon raqamlar", f"cl:{net}")]]
    show(chat, mid, title if rows else "Raqam topilmadi.", body + [[("↩️ Orqaga", "nn:0")]])


def confirm_number(chat, mid, net, code):
    c = next((c for c in countries(net) if str(c["code"]) == code), None)
    if not c: return show(chat, mid, "Bu davlatda raqam qolmadi.")
    price, nonce = sale(float(c["price"]), net), secrets.token_hex(4)
    state[chat] = ("number", nonce, net, code, price)
    show(chat, mid, f"📍 {esc(c['name'])}\n💵 <b>{money(price)}</b>\n\nSotib olasizmi?",
         [[("✅ Sotib olish", f"bn:{nonce}")], [("⬅️ Orqaga", f"co:{net}:0")]])


def order_view(chat, o, mid=None):
    status = {"wait": "⏳ Kod kutilmoqda", "done": "✅ Bajarildi", "cancel": "❌ Bekor qilindi"}.get(o["status"], o["status"])
    text = (f"<b>Raqam #{o['id']}</b> ({esc(o['country'])})\n📞 <code>{esc(o['phone'] or 'tayyorlanmoqda')}</code>\n"
            f"💵 {money(o['price'])}\n{status}")
    if o["code"]: text += f"\n🔑 Kod: <code>{esc(o['code'])}</code>"
    if o["password"]: text += f"\n🔒 Parol: <code>{esc(o['password'])}</code>"
    rows = []
    if o["status"] == "wait":
        rows = [[("🔄 Kodni olish", f"oc:{o['id']}")] + ([("❌ Bekor qilish", f"ox:{o['id']}")] if o["net"] != "tg" else [])]
    show(chat, mid, text, rows)


def orders_view(chat, u):
    for o in q("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 5", (u["id"],))[::-1]:
        order_view(chat, o)
    for o in q("SELECT * FROM smm_orders WHERE user_id=? ORDER BY id DESC LIMIT 5", (u["id"],))[::-1]:
        smm_order_view(chat, o)
    send(chat, "Oxirgi buyurtmalar ko‘rsatildi.", [[("📜 Barchasi (qisqa)", "hist:0")]])


def history_view(chat, mid, u, page):
    rows = q("""SELECT 'R' k, id, country t, price, status, created FROM orders WHERE user_id=?
                UNION ALL SELECT 'S', id, name, price, status, created FROM smm_orders WHERE user_id=? ORDER BY created DESC LIMIT 15 OFFSET ?""",
             (u["id"], u["id"], page * 15))
    text = "\n".join(f"{'📱' if r['k'] == 'R' else '🚀'} #{r['id']} {esc(r['t'][:40])}: {money(r['price'])} ({r['status']})" for r in rows) or "Buyurtma yo‘q."
    nav = ([("⬅️", f"hist:{page - 1}")] if page else []) + ([("➡️", f"hist:{page + 1}")] if len(rows) == 15 else [])
    show(chat, mid, text, [nav] if nav else [])


# ---------- SMM ----------
def smm_nets(chat, mid=None):
    nets = panel_networks() if multiplier() is not None else []
    if not nets: return show(chat, mid, "SMM xizmatlari hozircha yuklanmadi.")
    grid(chat, mid, "🚀 <b>SMM xizmatlar</b>\n\n👇 Kerakli tarmoqni tanlang:",
         [(n["code"], n["name"], f"sn:{n['code']}") for n in nets], "home")


def smm_cats(chat, mid, net):
    cats = panel_groups(net)
    if len(cats) == 1: return smm_list(chat, mid, net, cats[0]["code"])
    show(chat, mid, "Bo‘limni tanlang:", [[(f"{c['icon']} {c['name']} ({c['count']})", f"sc:{net}:{c['code']}:0")] for c in cats]
         + [[("⬅️ Tarmoqlar", "snp:0")]])


def smm_list(chat, mid, net, cat, page=0, word=""):
    mult = multiplier()
    if mult is None: return show(chat, mid, "Xizmatlar vaqtincha mavjud emas.")
    items = [s for s in services() if s["net"] == net and s["group"] == cat
             and word.lower() in f"{s['category']} {s['name']} {s['id']}".lower()]
    state[chat] = ("find_service", net, cat)
    page = max(0, min(page, (len(items) - 1) // 8))
    part = items[page * 8:(page + 1) * 8]
    text = "Xizmat raqamini tanlang (qidirish uchun so‘z yozing):\n\n" + "\n\n".join(
        f"<b>{i}.</b> {esc(s['name'][:90])}\n{money(price(s, 1000, mult))}{'' if s['type'] == 'package' else ' / 1000'}"
        for i, s in enumerate(part, page * 8 + 1))
    buttons = [(str(i), f"sv:{s['id']}") for i, s in enumerate(part, page * 8 + 1)]
    rows = [buttons[i:i + 4] for i in range(0, len(buttons), 4)]
    nav = ([("⬅️", f"sc:{net}:{cat}:{page - 1}")] if page else []) + ([("➡️", f"sc:{net}:{cat}:{page + 1}")] if (page + 1) * 8 < len(items) else [])
    show(chat, mid, text if items else "Xizmat topilmadi.", rows + ([nav] if nav else []) + [[("⬅️ Bo‘limlar", f"sn:{net}")]])


def smm_pick(chat, sid):
    s = next((s for s in services() if s["id"] == sid), None)
    if not s: return send(chat, "Xizmat topilmadi.")
    state[chat] = ("smm_link", {"sid": sid, "type": s["type"], "min": s["min"], "max": s["max"]})
    limits = "" if s["type"] in ("package", "custom comments") else f"\nMiqdor: {s['min']} – {s['max']}"
    send(chat, f"<b>{esc(s['name'])}</b>{limits}\n\nHavola yoki username yuboring:")


def smm_confirm(chat, d):
    s = next((s for s in services() if s["id"] == d["sid"]), None)
    mult = multiplier()
    if not s or mult is None: return send(chat, "Xizmat hozir mavjud emas.")
    qty = d.get("qty") or (1 if s["type"] == "package" else len(d.get("comments", "").split("\n")))
    d["total"], nonce = price(s, qty, mult), secrets.token_hex(4)
    state[chat] = ("smm_ok", nonce, d)
    send(chat, f"<b>{esc(s['name'])}</b>\n🔗 {esc(d['link'])}\n🔢 {qty}\n💵 <b>{money(d['total'])}</b>\n\nTasdiqlaysizmi?",
         [[("✅ Buyurtma berish", f"bs:{nonce}"), ("❌ Bekor", "cancel")]])


def smm_order_view(chat, o, mid=None):
    status = {"wait": "⏳ Bajarilmoqda", "done": "✅ Bajarildi", "cancel": "❌ Bekor, pul qaytarildi",
              "partial": "◐ Qisman, qolgani qaytarildi", "unknown": "❔ Admin tekshirmoqda"}[o["status"]]
    show(chat, mid, f"<b>SMM #{o['id']}</b> {esc(o['name'][:100])}\n🔗 {esc(o['link'])}\n🔢 {o['quantity']}  💵 {money(o['price'])}\n{status}",
         [[("🔄 Holatni yangilash", f"sr:{o['id']}")]] if o["status"] == "wait" else [])


# ---------- hisob, tarif, profil ----------
def account_view(chat, u):
    plan = plans()[u["plan"]][0] if u["plan_until"] > time.time() else "yo‘q"
    count = q("SELECT COUNT(*) n FROM orders WHERE user_id=?", (u["id"],), True)["n"]
    last = q("SELECT * FROM topups WHERE user_id=? ORDER BY id DESC LIMIT 5", (u["id"],))
    text = f"💰 Balans: <b>{money(u['balance'])}</b>\n♛ Tarif: {plan}\n📱 Olingan raqamlar: {count}"
    if last:
        text += "\n\nCheklar:\n" + "\n".join(f"#{t['id']} {money(t['sum'])}: " + {"wait": "kutilmoqda", "done": "tasdiqlandi", "rejected": "rad etildi"}[t["status"]] for t in last)
    send(chat, text)


def plans_view(chat):
    send(chat, "<b>Tariflar</b> (30 kun, raqam narxiga chegirma):\n" + "\n".join(f"{n}: {money(p)}, -{d}%" for n, p, d in plans().values()),
         [[(f"{n} sotib olish", f"pl:{i}")] for i, (n, p, d) in plans().items()])


def profile_view(chat, u, mid=None):
    base = WEBAPP or "sayt-manzili"
    show(chat, mid, f"👤 <b>{esc(u['name'])}</b>\nLogin: <code>{esc(u['login'])}</code>\nTelefon: {esc(u['phone'] or '-')}\nTelegram: {esc(u['tg'] or '-')}\n\n"
         f"📱 Raqam API: <code>{esc(base)}/api</code>\nKalit: <code>{u['apikey'] or 'yaratilmagan'}</code>\n\n"
         f"🚀 SMM API: <code>{esc(base)}/api/v2</code>\nKalit: <code>{u['smmkey'] or 'yaratilmagan'}</code>\n\n"
         f"🛡 IP cheklovi: {'yoqilgan' if u['iplock'] else 'o‘chiq'}, IP: {esc(u['ips'] or '-')}",
         [[("✏️ Ism", "ed:name"), ("📞 Telefon", "ed:phone"), ("✈️ Telegram", "ed:tg")],
          [("🔒 Parolni o‘zgartirish", "ed:pw")],
          [("📱 Raqam kaliti", "key:apikey"), ("🚀 SMM kaliti", "key:smmkey")],
          [("🗑 Raqam kalitini o‘chirish", "del:apikey"), ("🗑 SMM", "del:smmkey")],
          [("🌐 IP ro‘yxati", "ed:ips"), ("🛡 Yoqish/o‘chirish", "iplock")],
          [("📘 API qo‘llanma", "docs"), ("🚪 Chiqish", "logout")]])


DOCS = """<b>API qo‘llanma</b> (POST so‘rov)

<b>Virtual raqam: /api</b>
Kalit X-API-Key sarlavhasida yoki key maydonida.
action: balance, networks, countries (network), getnum (network, code), getsms (order_id), cancel (order_id)

<b>SMM: /api/v2</b>
Kalit key maydonida.
action: services, add (service, link, quantity), status (order yoki orders), balance"""


def tickets_view(chat, u):
    rows = q("SELECT * FROM tickets WHERE user_id=? ORDER BY id DESC LIMIT 5", (u["id"],))
    text = "\n\n".join(f"<b>#{t['id']} {esc(t['subject'])}</b>\n{esc(t['body'][:300])}\n💬 {esc(t['reply'] or 'javob kutilmoqda')}" for t in rows) or "Murojaat yo‘q."
    send(chat, text, [[("✍️ Yangi murojaat", "tk")]])


# ---------- admin ----------
ADMIN_ROWS = [[("📊 Statistika", "a:stats"), ("🧾 Cheklar", "a:receipts")],
              [("👥 Foydalanuvchilar", "a:users:0"), ("🔎 Qidirish", "a:find")],
              [("📦 Buyurtmalar", "a:orders:0"), ("🎧 Murojaatlar", "a:tickets")],
              [("⚙️ Sozlamalar", "a:settings"), ("📣 Hammaga xabar", "a:all")],
              [("🎨 Tarmoq logolari", "a:icons")]]
KEYS = {"tg_markup": "Telegram ustamasi %", "other_markup": "Boshqa raqam ustamasi %", "smm_markup": "SMM ustamasi %",
        "card": "Karta raqami", "owner": "Karta egasi"}
KEYS.update({f"{k}{i}": f"Tarif {i} {t}" for i in (1, 2, 3) for k, t in (("price", "narxi"), ("pct", "chegirmasi %"))})


def admins(): return sorted(ADMIN_IDS)


def receipt_card(chat, t):
    caption = f"Chek #{t['id']}: {t['login']}\nSumma: {money(t['sum'])}"
    markup = inline([[("✅ Tasdiqlash", f"a:ok:{t['id']}"), ("❌ Rad etish", f"a:no:{t['id']}")]])
    try:
        with open(f"{UPLOADS}/{t['file']}", "rb") as f:
            requests.post(f"https://api.telegram.org/bot{TOKEN}/sendPhoto", files={"photo": f}, timeout=60,
                          data={"chat_id": chat, "caption": caption, "reply_markup": json.dumps(markup)})
    except (OSError, requests.RequestException):
        send(chat, esc(caption), [[("✅ Tasdiqlash", f"a:ok:{t['id']}"), ("❌ Rad etish", f"a:no:{t['id']}")]])


def user_card(chat, uid, mid=None):
    u = q("SELECT * FROM users WHERE id=? AND admin=0", (uid,), True)
    if not u: return show(chat, mid, "Topilmadi.")
    show(chat, mid, f"<b>{esc(u['name'])}</b> ({esc(u['login'])})\nTelefon: {esc(u['phone'] or '-')}\nBalans: {money(u['balance'])}\n{'🚫 Bloklangan' if u['blocked'] else 'Faol'}",
         [[("💰 Balans ±", f"a:bal:{uid}"), ("🚫 Blok/ochish", f"a:block:{uid}")],
          [("🔒 Yangi parol", f"a:pw:{uid}"), ("📦 Buyurtmalari", f"a:uo:{uid}")]])


def admin_click(chat, mid, act, arg):
    if act == "stats":
        one = lambda s: q(s, one=True)[0]
        r = numapi_api("balance")
        lines = [f"👥 Foydalanuvchilar: {one('SELECT COUNT(*) FROM users WHERE admin=0')}",
                 "🧾 Kutilayotgan cheklar: " + str(one("SELECT COUNT(*) FROM topups WHERE status='wait'")),
                 f"🎧 Javobsiz murojaatlar: {one('SELECT COUNT(*) FROM tickets WHERE reply IS NULL')}"]
        for title, table in (("📱 Raqam", "orders"), ("🚀 SMM", "smm_orders")):
            x = q(f"SELECT COALESCE(SUM(price),0) s, COALESCE(SUM(price-cost),0) p FROM {table} WHERE status='done'", one=True)
            lines.append(f"{title} savdosi: {money(x['s'])}, foyda: {money(x['p'])}")
        lines.append(f"🌐 API balans: {money(r['balance']) if ok(r) else 'ulanmadi'}")
        days = q("""SELECT (created+18000)/86400 d, SUM(price) s FROM orders WHERE status='done' AND created>? GROUP BY d ORDER BY d""",
                 (int(time.time()) - 14 * 86400,))
        if days: lines.append("\nOxirgi 14 kun (raqam):\n" + "\n".join(f"{time.strftime('%d.%m', time.gmtime(d['d'] * 86400))}: {money(d['s'])}" for d in days))
        show(chat, mid, "\n".join(lines), ADMIN_ROWS)
    elif act == "receipts":
        rows = q("SELECT t.*, u.login FROM topups t JOIN users u ON u.id=t.user_id WHERE status='wait' ORDER BY t.id LIMIT 10")
        for t in rows: receipt_card(chat, t)
        if not rows: send(chat, "Kutilayotgan chek yo‘q.")
    elif act in ("ok", "no"):
        t, status = q("SELECT * FROM topups WHERE id=?", (arg,), True), "done" if act == "ok" else "rejected"
        if t and q("UPDATE topups SET status=? WHERE id=? AND status='wait'", (status, t["id"])):
            if act == "ok": q("UPDATE users SET balance=balance+? WHERE id=?", (t["sum"], t["user_id"]))
            note(t["user_id"], f"{t['sum']} so‘mlik chek: " + ("tasdiqlandi." if act == "ok" else "rad etildi."))
            send(chat, f"Chek #{t['id']} saqlandi.")
        else:
            send(chat, "Bu chek allaqachon ko‘rilgan.")
    elif act == "users":
        rows = q("SELECT * FROM users WHERE admin=0 ORDER BY id DESC LIMIT 11 OFFSET ?", (int(arg) * 10,))
        nav = ([("⬅️", f"a:users:{int(arg) - 1}")] if int(arg) else []) + ([("➡️", f"a:users:{int(arg) + 1}")] if len(rows) > 10 else [])
        show(chat, mid, "Foydalanuvchilar:", [[(f"{u['login']} • {money(u['balance'])}", f"a:u:{u['id']}")] for u in rows[:10]] + ([nav] if nav else []))
    elif act == "u":
        user_card(chat, arg, mid)
    elif act == "block":
        q("UPDATE users SET blocked=1-blocked WHERE id=? AND admin=0", (arg,))
        user_card(chat, arg, mid)
    elif act == "uo":
        u = q("SELECT * FROM users WHERE id=?", (arg,), True)
        if u: history_text(chat, "WHERE user_id=?", (u["id"],))
    elif act == "orders":
        history_text(chat, "", (), int(arg))
    elif act == "tickets":
        rows = q("SELECT t.*, u.login FROM tickets t JOIN users u ON u.id=t.user_id WHERE reply IS NULL ORDER BY t.id LIMIT 10")
        for t in rows:
            send(chat, f"<b>#{t['id']} {esc(t['subject'])}</b> ({esc(t['login'])})\n{esc(t['body'][:1500])}", [[("↩️ Javob berish", f"a:rp:{t['id']}")]])
        if not rows: send(chat, "Javobsiz murojaat yo‘q.")
    elif act == "icons":
        names = {net_key(c, n): n for c, n in numapi_networks()}
        names.update({net_key(n["code"], n["name"]): n["name"] for n in panel_networks()})
        show(chat, mid, "Logotip qo‘yiladigan tarmoqni tanlang:", [[(("✅ " if icon_id(k) else "") + n, f"a:icon:{k}")] for k, n in names.items()])
    elif act == "icon":
        state[chat] = ("admin", "icon", arg)
        send(chat, "Shu tarmoqning <b>premium emoji</b> logotipini yuboring (o‘chirish uchun -).\nBekor qilish: /bekor")
    elif act == "settings":
        show(chat, mid, "⚙️ O‘zgartirish uchun tanlang:", [[(f"{title}: {setting(k)}", f"a:set:{k}")] for k, title in KEYS.items()])
    elif act in ("find", "bal", "pw", "rp", "set", "all"):
        state[chat] = ("admin", act, arg)
        send(chat, {"find": "Login, ism yoki telefon yozing.", "bal": "Summa yozing (ayirish uchun -5000).",
                    "pw": "Yangi parol (kamida 8 belgi).", "rp": "Javob matnini yozing.", "set": "Yangi qiymatni yozing.",
                    "all": "Hammaga yuboriladigan xabarni yozing."}[act] + "\nBekor qilish: /bekor")


def history_text(chat, where, args, page=0):
    rows = q(f"SELECT * FROM orders {where} ORDER BY id DESC LIMIT 16 OFFSET ?", (*args, page * 15))
    extra = q(f"SELECT * FROM smm_orders {where} ORDER BY id DESC LIMIT 16 OFFSET ?", (*args, page * 15))
    text = "\n".join([f"📱 #{o['id']} u{o['user_id']} {esc(o['country'])} {money(o['price'])} {o['status']}" for o in rows[:15]]
                     + [f"🚀 #{o['id']} u{o['user_id']} {esc(o['name'][:30])} {money(o['price'])} {o['status']}" for o in extra[:15]])
    more = len(rows) > 15 or len(extra) > 15
    send(chat, text or "Buyurtma yo‘q.", [[("➡️ Keyingi", f"a:orders:{page + 1}")]] if more and not where else None)


def admin_input(chat, act, arg, text):
    if act == "find":
        rows = q("SELECT * FROM users WHERE admin=0 AND (login LIKE ? OR name LIKE ? OR phone LIKE ?) LIMIT 10", [f"%{text}%"] * 3)
        return send(chat, "Natija:" if rows else "Topilmadi.", [[(f"{u['login']} • {money(u['balance'])}", f"a:u:{u['id']}")] for u in rows])
    if act == "bal":
        try: amount = int(text.replace(" ", ""))
        except ValueError: amount = 0
        if not amount or not q("UPDATE users SET balance=balance+? WHERE id=? AND admin=0 AND balance+?>=0", (amount, arg, amount)):
            return send(chat, "Summa noto‘g‘ri yoki balans manfiy bo‘lib qoladi.")
        log.info("Admin (bot) balans: user=%s summa=%s", arg, amount)
        note(int(arg), f"Admin balansingizni o‘zgartirdi: {amount:+} so‘m.")
    elif act == "pw":
        if len(text) < 8: return send(chat, "Parol kamida 8 belgi bo‘lsin.")
        q("UPDATE users SET pw=? WHERE id=? AND admin=0", (generate_password_hash(text), arg))
    elif act == "rp":
        t = q("SELECT user_id FROM tickets WHERE id=?", (arg,), True)
        if t:
            q("UPDATE tickets SET reply=? WHERE id=?", (text[:3000], arg))
            note(t["user_id"], f"Murojaatingizga javob: {text[:500]}")
    elif act == "all":
        for u in q("SELECT id FROM users WHERE admin=0"): note(u["id"], text[:1000])
    elif act == "set":
        if arg not in KEYS: return
        if arg not in ("card", "owner"):
            try:
                if not 0 <= float(text) <= 10_000_000 or (arg.startswith("price") and not text.isdigit()): raise ValueError
            except ValueError:
                return send(chat, "Faqat 0 yoki undan katta son yozing.")
        q("UPDATE settings SET v=? WHERE k=?", (text, arg))
    send(chat, "✅ Saqlandi.")


# ---------- xabarlar ----------
def save_receipt(u, photo, amount):
    r = tg("getFile", file_id=photo["file_id"])
    try:
        data = requests.get(f"https://api.telegram.org/file/bot{TOKEN}/{r['result']['file_path']}", timeout=60).content
    except (KeyError, requests.RequestException):
        return False
    if not data or len(data) > 5 * 1024 * 1024 or data[:3] != b"\xff\xd8\xff": return False
    name = f"{uuid.uuid4().hex}.jpg"
    with open(f"{UPLOADS}/{name}", "wb") as f: f.write(data)
    q("INSERT INTO topups(user_id,sum,file,status,created) VALUES(?,?,?,'wait',?)", (u["id"], amount, name, int(time.time())))
    return True


def guest_input(chat, m, text, step):
    if step[0] == "login_name":
        state[chat] = ("login_pw", text.lower())
        return send(chat, "Parolni yuboring (xabar darhol o‘chiriladi).")
    tg("deleteMessage", chat_id=chat, message_id=m["message_id"])
    n, t = bot_fails.get(chat, (0, 0))
    if n >= 5 and time.time() - t < 300: return send(chat, "Juda ko‘p urinish. 5 daqiqa kuting.")
    u = q("SELECT * FROM users WHERE login=?", (step[1],), True)
    if not u or not check_password_hash(u["pw"], text):
        bot_fails[chat] = (n + 1 if time.time() - t < 300 else 1, time.time())
        state.pop(chat, None)
        send(chat, "Login yoki parol xato.")
        return welcome(chat)
    if u["admin"] and check_password_hash(u["pw"], os.getenv("ADMIN_PASS", "ikromjon2010")) and os.getenv("ADMIN_PASS", "ikromjon2010") == "ikromjon2010":
        return send(chat, "Xavfsizlik uchun avval saytda admin parolini o‘zgartiring, keyin botga kiring.")
    state.pop(chat, None)
    link(chat, u["id"])
    send(chat, "✅ Kirdingiz.", markup=main_menu(account(chat)))


def on_message(m):
    if m["chat"]["type"] != "private": return
    chat, text = m["chat"]["id"], (m.get("text") or "").strip()
    u, step = account(chat), state.get(chat)
    if text == "/id": return send(chat, f"Sizning Telegram ID: <code>{chat}</code>")
    if not u:
        if step and step[0].startswith("login") and text and not text.startswith("/"):
            return guest_input(chat, m, text, step)
        state.pop(chat, None)
        return welcome(chat)
    if u["blocked"]: return send(chat, "Siz bloklangansiz.")
    buttons = [t for r in MENU for t in r] + ["🌐 Ilovani ochish", "🛠 Admin panel", "/admin", "/start", "/bekor"]
    if text in buttons:
        state.pop(chat, None)
        step = None
    if text in ("/start", "/bekor"): send(chat, "Bosh menyu.", markup=main_menu(u))
    elif text == "🌐 Ilovani ochish" and WEBAPP.startswith("https://"):
        send(chat, "Ilovani pastdagi tugma orqali oching.",
             markup={"inline_keyboard": [[{"text": "🌐 Ochish", "web_app": {"url": WEBAPP + "/tg"}}]]})
    elif text == MENU[0][0]: nets_view(chat)
    elif text == MENU[0][1]: smm_nets(chat)
    elif text == MENU[1][0]: orders_view(chat, u)
    elif text == MENU[1][1]:
        state[chat] = ("sum",)
        send(chat, "Summani yozing (1 000 – 10 000 000).")
    elif text == MENU[2][0]: account_view(chat, u)
    elif text == MENU[2][1]: plans_view(chat)
    elif text == MENU[3][0]: profile_view(chat, u)
    elif text == MENU[3][1]:
        rows = q("SELECT * FROM notes WHERE user_id=? ORDER BY id DESC LIMIT 10", (u["id"],))
        q("UPDATE notes SET seen=1 WHERE user_id=?", (u["id"],))
        send(chat, "\n\n".join(f"• {esc(n['text'])}" for n in rows) or "Xabar yo‘q.")
    elif text == MENU[4][0]: tickets_view(chat, u)
    elif text == MENU[4][1]:
        state[chat] = ("ai", [])
        send(chat, "✨ Savolingizni yozing. Chiqish uchun menyudan tanlang.")
    elif text in ("🛠 Admin panel", "/admin") and chat in ADMIN_IDS: send(chat, "🛠 <b>Admin panel</b>", ADMIN_ROWS)
    elif not step: send(chat, "Menyudan tanlang.", markup=main_menu(u))
    elif step[0] == "sum":
        amount = text.replace(" ", "")
        if not amount.isdecimal() or not 1000 <= int(amount) <= 10_000_000: return send(chat, "Summani raqam bilan yozing.")
        state[chat] = ("receipt", int(amount))
        send(chat, f"💳 <code>{esc(setting('card'))}</code>\n👤 {esc(setting('owner'))}\n\n{money(int(amount))} o‘tkazib, chek rasmini yuboring.")
    elif step[0] == "receipt":
        if not m.get("photo"): return send(chat, "Chekni rasm qilib yuboring yoki /bekor.")
        state.pop(chat)
        ok = save_receipt(u, m["photo"][-1], step[1])
        send(chat, "Chek yuborildi. Admin tasdiqlashini kuting." if ok else "Rasm qabul qilinmadi, qayta urinib ko‘ring.")
    elif not text: send(chat, "Matn yuboring.")
    elif step[0] == "find_country": countries_view(chat, None, step[1], word=text)
    elif step[0] == "find_service": smm_list(chat, None, step[1], step[2], word=text)
    elif step[0] == "smm_link":
        d = step[1]
        if not 3 <= len(text) <= 500 or any(c.isspace() for c in text): return send(chat, "Havola yoki username noto‘g‘ri.")
        d["link"] = text
        if d["type"] == "package": return smm_confirm(chat, d)
        state[chat] = ("smm_qty", d)
        send(chat, "Izohlarni yozing (har biri yangi qatorda):" if d["type"] == "custom comments" else f"Miqdorni yozing ({d['min']} – {d['max']}):")
    elif step[0] == "smm_qty":
        d = step[1]
        if d["type"] == "custom comments":
            lines = [x.strip() for x in text.splitlines() if x.strip()]
            d["comments"], count = "\n".join(lines), len(lines)
        else:
            count = int(text) if text.isdecimal() else 0
            d["qty"] = count
        if not d["min"] <= count <= d["max"]: return send(chat, f"Miqdor {d['min']} dan {d['max']} gacha bo‘lishi kerak.")
        if d["type"] == "poll":
            state[chat] = ("smm_answer", d)
            return send(chat, "Javob varianti raqamini yozing (1 – 20):")
        smm_confirm(chat, d)
    elif step[0] == "smm_answer":
        if not text.isdecimal() or not 1 <= int(text) <= 20: return send(chat, "1 dan 20 gacha son yozing.")
        step[1]["answer"] = int(text)
        smm_confirm(chat, step[1])
    elif step[0] == "ticket":
        state[chat] = ("ticket_body", text[:100])
        send(chat, "Muammoni batafsil yozing:")
    elif step[0] == "ticket_body":
        state.pop(chat)
        q("INSERT INTO tickets(user_id,subject,body,created) VALUES(?,?,?,?)", (u["id"], step[1], text[:3000], int(time.time())))
        send(chat, "Murojaat yuborildi.")
    elif step[0] == "edit":
        field = step[1]
        if field in ("name", "phone", "tg"):
            q(f"UPDATE users SET {field}=? WHERE id=?", (text[:100], u["id"]))
        elif field == "ips":
            q("UPDATE users SET ips=? WHERE id=?", (",".join([x.strip() for x in text.split(",") if x.strip() not in ("", "-")][:5]), u["id"]))
        state.pop(chat)
        send(chat, "✅ Saqlandi.")
    elif step[0] in ("old_pw", "new_pw"):
        tg("deleteMessage", chat_id=chat, message_id=m["message_id"])
        if step[0] == "old_pw":
            if not check_password_hash(u["pw"], text):
                state.pop(chat)
                return send(chat, "Eski parol xato.")
            state[chat] = ("new_pw",)
            return send(chat, "Yangi parolni yuboring (kamida 8 belgi).")
        if len(text) < 8: return send(chat, "Parol kamida 8 belgi bo‘lsin.")
        state.pop(chat)
        q("UPDATE users SET pw=? WHERE id=?", (generate_password_hash(text), u["id"]))
        link(chat, u["id"])
        send(chat, "✅ Parol o‘zgardi.")
    elif step[0] == "ai":
        now = time.time()
        used = [t for t in ai_hits.get(u["id"], []) if now - t < 86400]
        if not os.getenv("GROQ_API_KEY"): return send(chat, "Yordamchi hali sozlanmagan.")
        if len(used) >= DAILY: return send(chat, "Bugungi savollar limiti tugadi.")
        ai_hits[u["id"]] = used + [now]
        history = (step[1] + [{"role": "user", "content": text[:500]}])[-5:]
        answer = reply(history) or "Yordamchi hozir band, keyinroq urinib ko‘ring."
        state[chat] = ("ai", history + [{"role": "assistant", "content": answer[:500]}])
        send(chat, esc(answer))
    elif step[0] == "admin" and chat in ADMIN_IDS:
        state.pop(chat)
        if step[1] == "icon":
            found = next((e.get("custom_emoji_id") for e in m.get("entities", []) if e["type"] == "custom_emoji"), None)
            if not found and text != "-": return send(chat, "Bu premium emoji emas. Logolar menyusidan qayta tanlang.")
            q("DELETE FROM settings WHERE k=?", ("icon_" + step[2],))
            if found: q("INSERT INTO settings VALUES(?,?)", ("icon_" + step[2], found))
            return send(chat, "✅ Saqlandi.")
        admin_input(chat, step[1], step[2], text)


def on_callback(cb):
    chat, mid, p = cb["from"]["id"], cb["message"]["message_id"], cb["data"].split(":")
    tg("answerCallbackQuery", callback_query_id=cb["id"])
    u, kind = account(chat), p[0]
    if not u:
        if kind == "new":
            uid = q("INSERT INTO users(login,name,phone,tg,pw) VALUES(?,?,?,?,?)",
                    (f"tg{chat}" if not q("SELECT 1 FROM users WHERE login=?", (f"tg{chat}",), True) else f"tg{chat}_{secrets.token_hex(2)}",
                     cb["from"].get("first_name", "Mijoz")[:60], "", cb["from"].get("username", ""), generate_password_hash(secrets.token_hex(16))))
            link(chat, uid)
            send(chat, "✅ Hisob ochildi. Saytni «🌐 Ilovani ochish» tugmasi orqali parolsiz ishlatasiz.",
                 markup=main_menu(account(chat)))
        elif kind == "login":
            state[chat] = ("login_name",)
            send(chat, "Saytdagi loginingizni yuboring.")
        else:
            welcome(chat)
        return
    if u["blocked"]: return
    step = state.get(chat)
    if kind == "a":
        if chat in ADMIN_IDS: admin_click(chat, mid, p[1], p[2] if len(p) > 2 else None)
    elif kind == "nn": nets_view(chat, mid)
    elif kind == "co":
        word = step[2] if step and step[0] == "find_country" and step[1] == p[1] else ""
        countries_view(chat, mid, p[1], int(p[2]), word)
    elif kind in ("ct", "cl"): countries_view(chat, mid, p[1], sort="top" if kind == "ct" else "cheap")
    elif kind == "noop": return
    elif kind == "home":
        state.pop(chat, None)
        show(chat, mid, "Bosh menyu. Pastdagi tugmalardan tanlang.")
    elif kind == "pc": confirm_number(chat, mid, p[1], p[2])
    elif kind == "bn":
        if not step or step[0] != "number" or step[1] != p[1]: return
        state.pop(chat)
        _, _, net, code, price = step
        c = next((c for c in countries(net) if str(c["code"]) == code), None)
        if not c: return show(chat, mid, "Bu davlatda raqam qolmadi.")
        show(chat, mid, "⏳ Raqam olinmoqda…")
        oid, error = num_purchase(net, c, str(price))
        if error: return show(chat, mid, esc(error))
        order_view(chat, q("SELECT * FROM orders WHERE id=?", (oid,), True), mid)
    elif kind in ("oc", "ox"):
        o = q("SELECT * FROM orders WHERE id=? AND user_id=?", (p[1], u["id"]), True)
        if o:
            if o["status"] == "wait": num_check(o, kind == "ox")
            order_view(chat, q("SELECT * FROM orders WHERE id=?", (o["id"],), True), mid)
    elif kind == "hist": history_view(chat, mid, u, int(p[1]))
    elif kind == "snp": smm_nets(chat, mid)
    elif kind == "sn": smm_cats(chat, mid, p[1])
    elif kind == "sc": smm_list(chat, mid, p[1], p[2], int(p[3]))
    elif kind == "sv": smm_pick(chat, p[1])
    elif kind == "bs":
        if not step or step[0] != "smm_ok" or step[1] != p[1]: return
        state.pop(chat)
        d = step[2]
        show(chat, mid, "⏳ Yuborilmoqda…")
        _, error = panel_purchase(u["id"], d["sid"], d["link"], d.get("qty"), d.get("comments"), str(d["total"]), d.get("answer"))
        show(chat, mid, esc(error or "✅ Buyurtma qabul qilindi. Holati «Buyurtmalar»da."))
    elif kind == "sr":
        o = q("SELECT * FROM smm_orders WHERE id=? AND user_id=?", (p[1], u["id"]), True)
        if o:
            if o["status"] == "wait": panel_check(o)
            smm_order_view(chat, q("SELECT * FROM smm_orders WHERE id=?", (o["id"],), True), mid)
    elif kind == "cancel":
        state.pop(chat, None)
        show(chat, mid, "Bekor qilindi.")
    elif kind == "pl":
        i, now = int(p[1]), int(time.time())
        if i in plans():
            price = plans()[i][1]
            done = q("UPDATE users SET balance=balance-?, plan=?, plan_until=? WHERE id=? AND balance>=? AND plan_until<?",
                     (price, i, now + 30 * 86400, u["id"], price, now))
            send(chat, "✅ Tarif yoqildi." if done else "Balans yetarli emas yoki tarif faol.")
    elif kind == "ed":
        if p[1] == "pw":
            state[chat] = ("old_pw",)
            send(chat, "Eski parolni yuboring (xabar o‘chiriladi).")
        else:
            state[chat] = ("edit", p[1])
            send(chat, "IP manzillarni vergul bilan yozing (tozalash uchun -)." if p[1] == "ips" else "Yangi qiymatni yozing.")
    elif kind in ("key", "del") and p[1] in ("apikey", "smmkey"):
        q(f"UPDATE users SET {p[1]}=? WHERE id=?", (secrets.token_hex(24) if kind == "key" else "", u["id"]))
        profile_view(chat, account(chat), mid)
    elif kind == "iplock":
        q("UPDATE users SET iplock=1-iplock WHERE id=?", (u["id"],))
        profile_view(chat, account(chat), mid)
    elif kind == "docs": send(chat, DOCS)
    elif kind == "tk":
        state[chat] = ("ticket",)
        send(chat, "Murojaat mavzusini yozing:")
    elif kind == "logout":
        q("UPDATE users SET tgid=NULL WHERE id=?", (u["id"],))
        send(chat, "Chiqdingiz.", markup={"remove_keyboard": True})
        welcome(chat)


def handle(update):
    msg, cb = update.get("message"), update.get("callback_query")
    if not msg and not cb: return
    chat = (cb or msg)["from"]["id"]
    with locks[chat]:       # bitta foydalanuvchi xabarlari navbat bilan
        try:
            with app.app_context():
                g.user = account(chat)     # narxdagi tarif chegirmasi uchun
                if cb: on_callback(cb)
                else: on_message(msg)
        except Exception:
            log.exception("Bot xatosi")
            send(chat, "Xatolik yuz berdi, qayta urinib ko‘ring.")


def push():
    """Saytdagi yangi xabarlar, cheklar va murojaatlarni botga yetkazadi."""
    for u in q("SELECT id,tgid,tgnote FROM users WHERE tgid IS NOT NULL AND blocked=0"):
        for n in q("SELECT * FROM notes WHERE user_id=? AND id>? ORDER BY id LIMIT 10", (u["id"], u["tgnote"])):
            send(u["tgid"], "🔔 " + esc(n["text"]))
            q("UPDATE users SET tgnote=? WHERE id=?", (n["id"], u["id"]))
    for key, table in (("bot_topup", "topups"), ("bot_ticket", "tickets")):
        last = int(setting(key))
        for t in q(f"SELECT t.*, u.login FROM {table} t JOIN users u ON u.id=t.user_id WHERE t.id>? ORDER BY t.id LIMIT 10", (last,)):
            for a in admins():
                if table == "topups": receipt_card(a, t)
                else: send(a, f"🎧 Yangi murojaat ({esc(t['login'])}): {esc(t['subject'])}", [[("↩️ Javob berish", f"a:rp:{t['id']}")]])
            q("UPDATE settings SET v=? WHERE k=?", (str(t["id"]), key))


def prepare():
    for col in ("tgid INTEGER", "tgv TEXT", "tgnote INTEGER DEFAULT 0"):
        try: q("ALTER TABLE users ADD COLUMN " + col)
        except sqlite3.OperationalError: pass
    for key, table in (("bot_topup", "topups"), ("bot_ticket", "tickets")):
        q("INSERT OR IGNORE INTO settings VALUES(?,?)", (key, str(q(f"SELECT COALESCE(MAX(id),0) m FROM {table}", one=True)["m"])))


def pusher():
    while True:
        try: push()
        except Exception: log.exception("Bot xabarnoma xatosi")
        time.sleep(10)


def run():
    prepare()
    threading.Thread(target=pusher, daemon=True).start()
    log.info("Telegram bot ishga tushdi")
    offset, pool = 0, ThreadPoolExecutor(8)
    while True:
        r = tg("getUpdates", offset=offset, timeout=50)
        if not r.get("ok"):
            time.sleep(5)
            continue
        for update in r["result"]:
            offset = update["update_id"] + 1
            pool.submit(handle, update)


# ======================================================================
#  SAHIFALAR (HTML)
# ======================================================================

TEMPLATES = {
"_ui.html": r"""{% macro head() %}<h1>♕ Tariflar va chegirmalar</h1><p class="mute">Tarifni sotib oling: amal qilish muddati davomida har bir raqam narxiga doimiy chegirma qo‘llanadi.</p>{% endmacro %}
{% macro plan(i,p) %}<span class="pill">−{{p[2]}}% chegirma{% if i==3 %} · Eng foydali 🔥{% endif %}</span><h2>{{p[0]}}</h2><div class="cost">{{'{:,}'.format(p[1]).replace(',',' ')}} so‘m<small> / 30 kun</small></div>
<ul><li>Barcha raqamlar narxiga <b>−{{p[2]}}%</b></li><li>Amal qilish muddati: <b>30 kun</b></li><li>Sayt va API orqali olingan raqamlarga</li>{% if p[2] %}<li>~{{'{:,.0f}'.format(p[1]*100/p[2]).replace(',',' ')}} so‘mlik xariddan so‘ng foyda</li>{% endif %}</ul>{% endmacro %}
{% macro code(title,text) %}<div class="code"><div>{{title}}<button type="button" class="copy">Nusxa</button></div><pre>{{text}}</pre></div>{% endmacro %}
{% macro docs(root,guest) %}<h1><span class="blue">&lt;/&gt;</span> API hujjati</h1><p class="mute">Saytimizning ochiq API’si: Telegram, Instagram, TikTok, WhatsApp va boshqa tarmoqlar uchun raqamlarni o‘z botingiz yoki dasturingiz orqali avtomatik sotib oling.</p>
<p><a class="btn" href="{{'/register' if guest else '/profile'}}">{{'Kalit olish uchun ro‘yxatdan o‘ting' if guest else '🔑 API kalitim'}}</a></p>
<div class="card snowy"><h2>API nima va nimaga kerak</h2><p>API: ikkita dastur bir-biri bilan gaplashadigan til. Dasturingiz maxsus manzilga so‘rov yuboradi va javobni matn (JSON) ko‘rinishida oladi.</p>
{{code('so‘rov va javob','# So‘rov (siz yuborasiz):\n'~root~'api?key=SIZNING_KALITINGIZ&action=balance\n\n# Javob (server qaytaradi):\n{\n  "status": "ok",\n  "balance": 125000,\n  "currency": "UZS"\n}')}}
<h2>Bu API bilan nima qila olasiz</h2><p>Kalit <b>key</b> parametri yoki X-API-Key sarlavhasida yuboriladi.</p><div class="scroll"><table><tr><th>action<th>Parametrlar<th>Natija<tr><td>balance<td>—<td>balance<tr><td>networks<td>—<td>networks<tr><td>countries<td>network (tg)<td>code, name, price, stock<tr><td>getnum<td>network, code, max_price<td>order_id, phone, price<tr><td>getsms<td>order_id<td>state, phone, sms, password<tr><td>cancel<td>order_id (tg emas)<td>state</table></div>
{{code('Python misoli','import requests\nurl = "'~root~'api"\nh = {"X-API-Key": "KALIT"}\nr = requests.post(url, headers=h, data={"action": "getnum", "network": "tg", "code": "ID"}).json()\nprint(r)\nprint(requests.post(url, headers=h, data={"action": "getsms", "order_id": r["order_id"]}).json())')}}</div>{% endmacro %}
{% macro som(x) %}{{'{:,.0f}'.format(x|float).replace(',',' ')}} so‘m{% endmacro %}
{% macro csrf() %}<input type="hidden" name="csrf" value="{{session.csrf}}">{% endmacro %}
{% macro logo(name) %}{% set n=name|lower %}{% set hit=none %}{% set ns=namespace(s='',c='#3b6fd8') %}{% for k,s,c in [('telegram','telegram','#229ed9'),('instagram','instagram','#d6336c'),('tiktok','tiktok','#111'),('whatsapp','whatsapp','#25d366'),('youtube','youtube','#f00'),('google','google','#4285f4'),('facebook','facebook','#1877f2'),('twitter','x','#111'),('snapchat','snapchat','#d9b800'),('vkontakte','vk','#07f'),('mail.ru','maildotru','#005ff9'),('openai','openai','#10a37f'),('paypal','paypal','#003087'),('nvidia','nvidia','#76b900'),('discord','discord','#5865f2')] %}{% if k in n and not ns.s %}{% set ns.s=s %}{% set ns.c=c %}{% endif %}{% endfor %}<span class="logo-t" style="background:{{ns.c}}">{% if ns.s %}<img src="https://cdn.jsdelivr.net/npm/simple-icons@11.14.0/icons/{{ns.s}}.svg" alt="" onerror="this.replaceWith('{{name[0]|upper}}')">{% else %}{{name[0]|upper}}{% endif %}</span>{% endmacro %}""",
"admin/base.html": r"""{% extends "base.html" %}{% block body %}<h1>Admin panel</h1><p><a class="btn" href="/admin">Statistika</a> <a class="btn" href="/admin/receipts">Cheklar</a> <a class="btn" href="/admin/users">Foydalanuvchilar</a> <a class="btn" href="/admin/orders">Buyurtmalar</a> <a class="btn" href="/admin/tickets">Murojaatlar</a> <a class="btn" href="/admin/settings">Sozlamalar</a> </p>{% block panel %}{% endblock %}{% endblock %}""",
"admin/home.html": r"""{% extends "admin/base.html" %}{% block panel %}<div class="grid">{% for k,v in stats %}<div class="card royal">{{k}}<div class="big">{{v}}</div></div>{% endfor %}</div>
<div class="card" style="margin-top:16px"><h2>14 kunlik savdo</h2><div class="scroll"><div style="display:flex;gap:6px;align-items:flex-end;height:200px;min-width:520px">{% for c in chart %}<div style="flex:1;text-align:center;font-size:11px" title="{{c.sum}} so‘m, foyda {{c.profit}}"><div style="height:{{(c.sum/top*160)|int}}px;background:var(--gold);border-radius:4px 4px 0 0"></div>{{c.day}}</div>{% endfor %}</div></div></div>{% endblock %}""",
"admin/orders.html": r"""{% extends "admin/base.html" %}{% block panel %}<form><select name="status"><option value="">Barcha holatlar</option>{% for k,n in [('wait','Kutilmoqda'),('done','Bajarilgan'),('cancel','Bekor qilingan')] %}<option value="{{k}}" {{'selected' if k==status}}>{{n}}</option>{% endfor %}</select><select name="net"><option value="">Barcha tarmoqlar</option>{% for n in nets %}<option {{'selected' if n.net==net}}>{{n.net}}</option>{% endfor %}</select><button>Saralash</button></form><div class="card scroll"><table><tr><th>Login<th>Tarmoq<th>Davlat<th>Raqam<th>Narx<th>Holat{% for o in rows %}<tr><td>{{o.login}}<td>{{o.net}}<td>{{o.country}}<td>{{o.phone}}<td>{{o.price}}<td>{{o.status}}{% endfor %}</table></div><p>{% if page>1 %}<a class="btn" href="?page={{page-1}}&status={{status|urlencode}}&net={{net|urlencode}}">Oldingi</a>{% endif %} {% if more %}<a class="btn" href="?page={{page+1}}&status={{status|urlencode}}&net={{net|urlencode}}">Keyingi</a>{% endif %}</p>{% endblock %}""",
"admin/receipts.html": r"""{% extends "admin/base.html" %}{% block panel %}<p>{% for k,n in [('wait','Kutilmoqda'),('done','Tasdiqlangan'),('rejected','Rad etilgan')] %}<a href="?status={{k}}">{% if k==status %}<b><u>{{n}}</u></b>{% else %}{{n}}{% endif %}</a> &nbsp; {% endfor %}</p><div class="card scroll"><table>{% for t in rows %}<tr><td><a href="/admin/users/{{t.user_id}}"><u>{{t.login}}</u></a><td>{{t.sum}} so‘m<td><a href="/receipt/{{t.file}}" target="_blank"><u>Chek</u></a><td>{% if t.status=='wait' %}<form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}"><input type="hidden" name="id" value="{{t.id}}"><button name="act" value="done">Tasdiqlash</button> <button name="act" value="rejected">Rad etish</button></form>{% endif %}{% else %}<tr><td>Chek yo‘q{% endfor %}</table></div><p>{% if page>1 %}<a class="btn" href="?page={{page-1}}&status={{status|urlencode}}">Oldingi</a>{% endif %} {% if more %}<a class="btn" href="?page={{page+1}}&status={{status|urlencode}}">Keyingi</a>{% endif %}</p>{% endblock %}""",
"admin/settings.html": r"""{% extends "admin/base.html" %}{% block panel %}<form method="post" class="card"><input type="hidden" name="csrf" value="{{session.csrf}}"><label>Telegram ustamasi, %<input name="tg_markup" value="{{s.tg_markup}}"></label><label>Boshqa raqamlar ustamasi, %<input name="other_markup" value="{{s.other_markup}}"></label><label>SMM ustamasi, %<input name="smm_markup" value="{{s.smm_markup}}"></label><label>Karta raqami<input name="card" value="{{s.card}}"></label><label>Karta egasi<input name="owner" value="{{s.owner}}"></label>{% for i,p in plans.items() %}<h2>{{p[0]}} tarifi</h2><label>Narxi, so‘m<input name="price{{i}}" value="{{s['price%d' % i]}}"></label><label>Chegirma, %<input name="pct{{i}}" value="{{s['pct%d' % i]}}"></label>{% endfor %}<button>Saqlash</button></form>{% endblock %}""",
"admin/tickets.html": r"""{% extends "admin/base.html" %}{% block panel %}<form method="post" class="card"><input type="hidden" name="csrf" value="{{session.csrf}}"><h2>Hammaga xabar</h2><input type="hidden" name="do" value="all"><textarea name="text" maxlength="1000" required></textarea><button>Yuborish</button></form>{% for t in rows %}<form method="post" class="card"><input type="hidden" name="csrf" value="{{session.csrf}}"><b>{{t.login}}: {{t.subject}}</b><p>{{t.body}}</p>{% if t.reply %}<p class="mute">{{t.reply}}</p>{% else %}<input type="hidden" name="id" value="{{t.id}}"><input name="reply" placeholder="Javob" required><button>Javob berish</button>{% endif %}</form>{% endfor %}{% endblock %}""",
"admin/user.html": r"""{% extends "admin/base.html" %}{% block panel %}<div class="card"><h2>{{u.login}}</h2>{{u.name}}, {{u.phone}}, {{u.tg}}<div class="big">{{u.balance}} so‘m</div></div><form method="post" class="card"><input type="hidden" name="csrf" value="{{session.csrf}}"><input name="sum" type="number" placeholder="Summa (ayirish uchun minus)"><button name="do" value="balance">Balansni o‘zgartirish</button></form><form method="post" class="card"><input type="hidden" name="csrf" value="{{session.csrf}}"><input name="pw" type="password" placeholder="Yangi parol"><button name="do" value="password">Parolni almashtirish</button> <button name="do" value="block">{{'Blokdan chiqarish' if u.blocked else 'Bloklash'}}</button></form><div class="card scroll"><h2>Buyurtmalar</h2><table>{% for o in orders %}<tr><td>{{o.net}}<td>{{o.phone}}<td>{{o.price}} so‘m<td>{{o.status}}{% endfor %}</table></div><div class="card scroll"><h2>To‘lovlar</h2><table>{% for t in topups %}<tr><td>{{t.sum}} so‘m<td>{{t.status}}<td><a href="/receipt/{{t.file}}"><u>Chek</u></a>{% endfor %}</table></div>{% endblock %}""",
"admin/users.html": r"""{% extends "admin/base.html" %}{% block panel %}<form><input name="q" value="{{text}}" placeholder="Login, ism yoki telefon"><button>Qidirish</button></form><div class="card scroll"><table><tr><th>Login<th>Telefon<th>Balans<th>Holat{% for u in rows %}<tr><td><a href="/admin/users/{{u.id}}"><u>{{u.login}}</u></a><td>{{u.phone}}<td>{{u.balance}} so‘m<td>{{'Bloklangan' if u.blocked else 'Faol'}}{% endfor %}</table></div><p>{% if page>1 %}<a class="btn" href="?page={{page-1}}&q={{text|urlencode}}">Oldingi</a>{% endif %} {% if more %}<a class="btn" href="?page={{page+1}}&q={{text|urlencode}}">Keyingi</a>{% endif %}</p>{% endblock %}""",
"auth.html": r"""{% extends 'base.html' %}{% block body %}<form method="post" class="card snowy auth {{'reg' if reg}}"><div class="badge">{{'👤' if reg else '🛡'}}</div><h1>{{'Hisob yaratish' if reg else 'Xush kelibsiz!'}}</h1><p class="mute">{{'Virtual raqamlar tizimidan foydalanish uchun ro‘yxatdan o‘ting' if reg else 'Shaxsiy kabinetingizga kirish uchun ma’lumotlarni kiriting'}}</p><input type="hidden" name="csrf" value="{{session.csrf}}">
<div class="fields">{% if reg %}<label>To‘liq ismingiz<span class="field"><input name="name" type="text" placeholder="Masalan: Sardor Aliyev" required></span></label><label>Login (username)<span class="field"><input name="login" type="text" placeholder="Masalan: sardor_01" required></span></label><label>Telefon raqam<span class="field"><input name="phone" type="tel" placeholder="+998 90 123 45 67" required></span></label><label>Telegram username<span class="field"><input name="tg" type="text" placeholder="@username"></span></label><label>Parol<span class="field"><input name="pw" type="password" placeholder="Kamida 8 ta belgi" required><button type="button" class="eye" aria-label="Parolni ko‘rsatish">👁</button></span></label><label>Parolni takrorlang<span class="field"><input name="pw2" type="password" placeholder="Parolni qayta kiriting" required><button type="button" class="eye" aria-label="Parolni ko‘rsatish">👁</button></span></label>{% else %}<label>Foydalanuvchi nomi (login)<span class="field"><input name="login" type="text" placeholder="Loginingizni kiriting" required></span></label><label>Parol<span class="field"><input name="pw" type="password" placeholder="••••••••" required><button type="button" class="eye" aria-label="Parolni ko‘rsatish">👁</button></span></label>{% endif %}</div>
<button class="wide-btn">{{'Ro‘yxatdan o‘tish' if reg else 'Tizimga kirish'}}</button><p class="mute">{{'Hisobingiz bormi?' if reg else 'Hali hisobingiz yo‘qmi?'}} <a class="blue" href="{{'/login' if reg else '/register'}}"><b>{{'Kirish' if reg else 'Ro‘yxatdan o‘tish'}} →</b></a></p></form>{% endblock %}""",
"base.html": r"""<!doctype html><html lang="uz" class="{{'tgapp' if session.tgapp}}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RoyalSms</title><link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;600;800&display=swap" rel="stylesheet"><link rel="stylesheet" href="/static/style.css">
<script>const R=document.documentElement;try{R.dataset.theme=localStorage.theme||'dark';if(localStorage.snow=='off')R.classList.add('nosnow')}catch(e){}
function tt(){R.dataset.theme=R.dataset.theme=='dark'?'light':'dark';try{localStorage.theme=R.dataset.theme}catch(e){}}
function ts(){const o=R.classList.toggle('nosnow');try{localStorage.snow=o?'off':'on'}catch(e){}}</script>
<header><a class="brand" href="/"><em>♛</em><span>Royal<b>Sms</b><small>Virtual raqamlar</small></span></a>
{% if user %}{% for u,n in [('/','⌂ Bosh sahifa'),('/services','▦ Xizmatlar'),('/plans','♕ Tariflar'),('/orders','▤ Buyurtmalar'),('/support','🎧 Murojaat'),('/docs','</> API')] %}<a class="h {{'on' if request.path==u or (u=='/services' and (request.path=='/buy' or request.path.startswith('/smm')))}}" href="{{u}}">{{n}}</a>{% endfor %}{% if user.admin or session.tgadmin %}<a class="h" href="/admin">Admin</a>{% endif %}<i class="gap"></i>
{% else %}{% for t,n in [('bosh','⌂ Bosh sahifa'),('tariflar','♕ Tariflar'),('api','</> API')] %}<a class="h" data-t="{{t}}" href="/#{{t}}">{{n}}</a>{% endfor %}<i class="gap"></i>{% endif %}
<button class="ico" onclick="tt()" title="Yorug‘/qorong‘i">☼</button><button class="ico" onclick="ts()" title="Qor">❄</button>
{% if user %}<a class="btn dim" href="/notes" title="Xabarlar">🔔{% if unread %}<sup>{{unread}}</sup>{% endif %}</a><a class="btn dim money" href="/topup">{{'{:,.0f}'.format(user.balance|float).replace(',',' ')}} so‘m ＋</a><span class="btn dim who"><a href="/profile"><i>{{(user.name or user.login)[0]|upper}}</i>{{user.login}}</a><a href="/logout" title="Chiqish">⎋</a></span>
{% else %}<a class="btn dim" href="/login">Kirish</a><a class="btn" href="/register">Ro‘yxatdan o‘tish</a>{% endif %}</header>
{% if session.tgapp and user %}<nav class="tabs">{% for u,i,n in [('/','⌂','Asosiy'),('/services','▦','Xizmatlar'),('/orders','▤','Buyurtma'),('/topup','💳','To‘ldirish'),('/profile','👤','Profil')] %}<a href="{{u}}" class="{{'on' if request.path==u}}"><i>{{i}}</i>{{n}}</a>{% endfor %}</nav>{% endif %}
<div class="lights" aria-hidden="true">{% for n in range(40) %}<i></i>{% endfor %}</div>
<div class="snow" aria-hidden="true">{% for n in range(45) %}<i style="left:{{(n*37)%100}}%;width:{{3+n%5}}px;height:{{3+n%5}}px;animation-duration:{{10+n%9}}s;animation-delay:-{{(n*13)%19}}s"></i>{% endfor %}</div>
<main class="{{"" if user or wide else "guest"}}" style="{{'margin:auto' if wide}}">{% for m in get_flashed_messages() %}<div class="flash">{{m}}</div>{% endfor %}{% block body %}{% endblock %}</main>
<footer><div class="trees" aria-hidden="true">🌲🌲🌲</div><b>♛ RoyalSms</b><p>{% for u,n in [('/','Bosh sahifa'),('/buy','Raqam olish'),('/plans','Tariflar'),('/support','Murojaat'),('/docs','API hujjati')] %}<a href="{{u}}">{{n}}</a>{% endfor %}</p><small>© RoyalSms. Barcha huquqlar himoyalangan.</small></footer>
<script>document.querySelectorAll('.copy').forEach(b=>b.onclick=()=>navigator.clipboard.writeText(b.closest('.code').querySelector('pre').innerText).then(()=>b.textContent='Nusxalandi'));
document.querySelectorAll('.eye').forEach(b=>b.onclick=()=>{const i=b.previousElementSibling;i.type=i.type=='password'?'text':'password'});document.querySelectorAll('.cp').forEach(b=>b.onclick=()=>navigator.clipboard.writeText(b.dataset.v).then(()=>b.textContent='Nusxalandi'));
document.querySelectorAll('.find').forEach(i=>i.oninput=()=>document.querySelectorAll(i.dataset.t).forEach(x=>x.hidden=!x.dataset.n.includes(i.value.trim().toLowerCase())))</script><button type="button" id="ai-btn" aria-label="AI yordamchi" title="AI yordamchi"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 4l2 6 6 2-6 2-2 6-2-6-6-2 6-2zM18 2l1 3 3 1-3 1-1 3-1-3-3-1 3-1zM18 15l.8 2.2L21 18l-2.200.8L18 21l-.8-2.200L15 18l2.200-.8z"/></svg></button>
<section id="ai" hidden aria-label="AI yordamchi"><div class="ai-head"><b>✨ AI yordamchi</b><button type="button" id="ai-x" aria-label="Yopish">✕</button></div>
<div id="ai-log" aria-live="polite"><p class="a">Salom! RoyalSms bo‘yicha savolingizni yozing.</p></div>
<div class="ai-send"><input id="ai-in" maxlength="500" placeholder="Savolingiz…"><button type="button" id="ai-go" aria-label="Yuborish">➤</button></div></section>
<script>(()=>{const $=i=>document.getElementById(i),box=$('ai'),log=$('ai-log'),inp=$('ai-in'),h=[];let wait=false;
const add=(c,t)=>{const p=document.createElement('p');p.className=c;p.textContent=t;log.append(p);log.scrollTop=log.scrollHeight;return p};
$('ai-btn').onclick=()=>{box.hidden=!box.hidden;if(!box.hidden)inp.focus()};$('ai-x').onclick=()=>box.hidden=true;
async function ask(){const t=inp.value.trim();if(!t||wait)return;wait=true;inp.value='';add('u',t);h.push({role:'user',content:t});const p=add('a','Yozmoqda…');
try{const d=new FormData();d.append('csrf','{{session.csrf}}');d.append('history',JSON.stringify(h.slice(-5)));const r=await (await fetch('/assistant',{method:'POST',body:d})).json();p.textContent=r.answer;h.push({role:'assistant',content:r.answer})}
catch(e){p.textContent='Xatolik. Sahifani yangilab, qayta urinib ko‘ring.';h.pop()}wait=false;log.scrollTop=log.scrollHeight}
$('ai-go').onclick=ask;inp.onkeydown=e=>{if(e.key=='Enter')ask();if(e.key=='Escape')box.hidden=true}})()</script>
</html>""",
"buy.html": r"""{% extends 'base.html' %}{% block body %}{% import '_ui.html' as ui %}
{% if not request.args.get('net') %}<h1>📱 Raqam olish</h1><p class="mute">Tarmoqni tanlang, so‘ng davlatni. Kodni shu saytda olasiz.</p><div class="card"><h2><i class="num">1</i> Tarmoqni tanlang</h2><input class="find" data-t=".nt" placeholder="🔍 Tarmoqni qidirish… (masalan: Instagram)"><span class="mute">{{nets|length}} ta tarmoq</span><div class="grid">{% for c,n in nets %}<a class="tile nt" data-n="{{n|lower}}" href="/buy?net={{c|urlencode}}">{{ui.logo(n)}}<div><b>{{n}}</b><small>Davlatni tanlang</small></div>›</a>{% endfor %}</div></div>
{% else %}{% set nn=(nets|selectattr('0','equalto',net)|first)[1] %}<h1>{{ui.logo(nn)}} {{nn}} raqam sotib olish</h1><p class="mute">Davlatni tanlang, kodni “Buyurtmalar” sahifasida olasiz.</p><div class="card banner"><div><i class="num">1</i> Tanlangan tarmoq: <b>{{nn}}</b></div><a class="btn dim" href="/buy">Tarmoqni o‘zgartirish</a></div>
<div class="buy"><div class="card"><h2><i class="num">2</i> Davlatni tanlang ({{rows|length}} ta)</h2><div class="bar"><input class="find" data-t=".co" placeholder="🔍 Davlatni qidirish…"><select id="sort"><option value="1">Narx: arzondan</option><option value="-1">Narx: qimmatdan</option></select><a class="btn dim" href="/buy?net={{net|urlencode}}" title="Yangilash">⟳</a></div>
<div class="grid" id="list">{% for c in rows|sort(attribute='price') %}{% set p=price(c.price|float,net) %}<button type="button" class="tile co" data-n="{{c.name|lower}} {{c.code|string|lower}}" data-name="{{c.name}}" data-code="{{c.code}}" data-p="{{p}}" data-stock="{{c.stock}}"><div>{% if c|iso %}<img class="flag" src="https://flagcdn.com/w40/{{c|iso}}.png" alt="" loading="lazy">{% else %}🌐 {% endif %}<b>{{c.name}}</b><small>{{c.stock}} ta <strong>{{ui.som(p)}}</strong></small></div></button>{% else %}<p>Hozircha raqam yo‘q. Boshqa tarmoqni tanlang.</p>{% endfor %}</div></div>
<form method="post" class="card order" id="f">{{ui.csrf()}}<input type="hidden" name="code"><input type="hidden" name="shown"><h2>🧾 Buyurtma ma’lumoti</h2><div class="row">Tarmoq <b>{{nn}}</b></div><div class="row">Davlat <b id="dn">tanlanmagan</b></div><div class="row">Mavjud <b id="ds">—</b></div><div class="row">Balansingiz <b>{{ui.som(user.balance)}}</b></div><div class="row">To‘lov summasi <b id="dp">—</b></div><button class="wide-btn" id="go" disabled>Davlatni tanlang</button>{% if net=='tg' %}<small class="mute">Telegram raqami bekor qilinmaydi.</small>{% endif %}</form></div>
<script>const $=i=>document.getElementById(i),f=$('f');document.querySelectorAll('.co').forEach(e=>e.onclick=()=>{const x=e.dataset;document.querySelectorAll('.co').forEach(o=>o.classList.toggle('sel',o==e));$('dn').textContent=x.name;$('ds').textContent=x.stock+' ta';$('dp').textContent=(+x.p).toLocaleString('ru')+' so‘m';f.code.value=x.code;f.shown.value=x.p;$('go').disabled=false;$('go').textContent='Sotib olish'});
$('sort').onchange=e=>[...document.querySelectorAll('.co')].sort((a,b)=>(a.dataset.p-b.dataset.p)*e.target.value).forEach(x=>$('list').append(x));f.onsubmit=()=>$('go').disabled=true</script>{% endif %}{% endblock %}""",
"docs.html": r"""{% extends 'base.html' %}{% block body %}{% import '_ui.html' as ui %}{{ui.docs(request.url_root,false)}}
<div class="card" style="margin-top:24px"><h2>🚀 SMM xizmatlar API</h2><p>Manzil: <b>{{request.url_root}}api/v2</b>. So‘rov POST usulida yuboriladi, <b>key</b> maydoniga Profildagi SMM API kaliti yoziladi.</p>
<div class="scroll"><table><tr><th>action<th>Parametrlar<th>Natija<tr><td>services<td>—<td>service, name, type, category, rate, min, max<tr><td>add<td>service, link, quantity (izohli xizmatda comments, so‘rovnomada answer_number)<td>order<tr><td>status<td>order yoki orders (vergul bilan)<td>status, charge, remains, currency<tr><td>balance<td>—<td>balance, currency</table></div>
<p class="mute">rate: 1000 ta uchun narx (paket xizmatida bitta paket narxi), so‘mda. Xato bo‘lsa javobda error maydoni keladi.</p>
{{ui.code('Python misoli','import requests\nurl = "'~request.url_root~'api/v2"\nkey = "SMM_KALIT"\nr = requests.post(url, data={"key": key, "action": "add", "service": 1, "link": "https://t.me/kanal", "quantity": 100}).json()\nprint(r)\nprint(requests.post(url, data={"key": key, "action": "status", "order": r["order"]}).json())')}}</div>{% endblock %}""",
"home.html": r"""{% extends 'base.html' %}{% block body %}{% import '_ui.html' as ui %}
<div class="card banner"><div><b class="blue">✨ Shaxsiy kabinet</b><h1>Xush kelibsiz, {{user.name}}! 👋</h1><span class="mute">Virtual raqamlar olish, hisobni boshqarish va buyurtmalar tarixini kuzatish paneli.</span></div><div><a class="btn" href="/buy">⊕ Yangi raqam olish</a> <a class="btn dim" href="/topup">Balansni to‘ldirish</a></div></div>
<div class="card ny"><svg class="xmas" viewBox="0 0 100 120" aria-hidden="true"><ellipse cx="50" cy="114" rx="48" ry="5" fill="#eef4ff"/><rect x="44" y="90" width="12" height="22" fill="#8b5a2b"/><path d="M50 62L88 96Q50 104 12 96Z" fill="#15904a"/><path d="M12 96q9.5 -7 19.0 -1t19.0 0t19.0 0t19.0 1q-38 9 -76 0" fill="#fff"/><path d="M50 45L81 75Q50 83 19 75Z" fill="#15904a"/><path d="M19 75q7.75 -7 15.5 -1t15.5 0t15.5 0t15.5 1q-31 9 -62 0" fill="#fff"/><path d="M50 27L74 55Q50 63 26 55Z" fill="#15904a"/><path d="M26 55q6.0 -7 12.0 -1t12.0 0t12.0 0t12.0 1q-24 9 -48 0" fill="#fff"/><path d="M50 12L67 37Q50 45 33 37Z" fill="#15904a"/><path d="M33 37q4.25 -7 8.5 -1t8.5 0t8.5 0t8.5 1q-17 9 -34 0" fill="#fff"/><circle cx="36" cy="84" r="3.5" fill="#ef4444"/><circle cx="62" cy="88" r="3.5" fill="#facc15"/><circle cx="50" cy="70" r="3.5" fill="#60a5fa"/><circle cx="39" cy="61" r="3.5" fill="#facc15"/><circle cx="62" cy="63" r="3.5" fill="#ef4444"/><circle cx="53" cy="46" r="3.5" fill="#f472b6"/><circle cx="46" cy="30" r="3.5" fill="#60a5fa"/><circle cx="73" cy="90" r="3.5" fill="#60a5fa"/><path d="M50 0l3.5 8 8.5 .8-6.5 5.6 2 8.4-7.500-4.500-7.500 4.500 2-8.400-6.500-5.600 8.500-.8z" fill="#fbbf24"/><rect x="18" y="98" width="19" height="15" rx="1.500" fill="#ef4444"/><rect x="26.0" y="98" width="3" height="15" fill="#fde047"/><rect x="17" y="96" width="21" height="4" fill="#ef4444"/><rect x="39" y="98" width="13" height="15" rx="1.500" fill="#8b5cf6"/><rect x="44.0" y="98" width="3" height="15" fill="#fde047"/><rect x="38" y="96" width="15" height="4" fill="#8b5cf6"/><rect x="64" y="98" width="19" height="15" rx="1.500" fill="#3b82f6"/><rect x="72.0" y="98" width="3" height="15" fill="#fff"/><rect x="63" y="96" width="21" height="4" fill="#3b82f6"/></svg><div class="ny-t"><span>❄ <span id="yr"></span>-YIL</span><h2>Yangi yil yaqinlashmoqda!</h2><p>Bayram arafasida ham raqamlar va kodlar bir zumda — biz 24/7 ishlaymiz.</p></div><div class="clock">{% for n in ['KUN','SOAT','DAQIQA','SONIYA'] %}<div><b>00</b>{{n}}</div>{% endfor %}</div></div>
<div class="grid">{% for i,t,v,l,h in [('👛','Joriy balansingiz',ui.som(user.balance),'To‘ldirish','/topup'),('%','Tarif va chegirma','Tarif yo‘q' if plan=='yo‘q' else plan,'Chegirma olish','/plans'),('▤','Olingan raqamlar',count~' ta','Barchasini ko‘rish','/orders'),('🔔','Yangi xabarlar',unread~' ta','Ko‘rish','/notes')] %}<a class="card stat" href="{{h}}"><em>{{i}}</em><div><span class="mute">{{t}}</span><h2>{{v}}</h2><b class="blue">{{l}} →</b></div></a>{% endfor %}</div>
<div class="grid wide3">{% for i,t,d,h in [('📱','Raqam sotib olish','Tarmoq va davlatni tanlang, kod shu saytda','/buy'),('💎','Tarif va chegirmalar','Tarif oling, har bir raqam arzonroq','/plans'),('💳','Hisobni to‘ldirish','Karta orqali balans to‘ldirish','/topup')] %}<a class="card stat" href="{{h}}"><em>{{i}}</em><div style="flex:1"><h2>{{t}}</h2><span class="mute">{{d}}</span></div>›</a>{% endfor %}</div>
<div class="card"><h2>Oxirgi raqamlar</h2><div class="scroll"><table>{% for o in recent %}<tr><td>{{o.phone}}<td>{{o.country}}<td>{{ui.som(o.price)}}<td>{{o.code or ('Kutilmoqda' if o.status=='wait' else 'Bekor')}}{% else %}<tr><td class="mute">Hali raqam olmagansiz.{% endfor %}</table></div></div>
<script>const Y=new Date().getFullYear()+1;document.getElementById('yr').textContent=Y;(function t(){const s=Math.max(0,Math.floor((new Date(Y,0,1)-new Date())/1000));[s/86400,s/3600%24,s/60%60,s%60].forEach((v,i)=>document.querySelectorAll('.clock b')[i].textContent=String(Math.floor(v)).padStart(2,'0'));setTimeout(t,1000)})()</script>{% endblock %}""",
"landing.html": r"""{% set wide=true %}{% extends 'base.html' %}{% block body %}{% import '_ui.html' as ui %}
<section id="bosh" class="tab hero"><div><span class="pill">● Telegram, Instagram, WhatsApp va boshqa tarmoqlar uchun raqamlar</span><h1><span class="grad">Virtual raqamlarni</span> soniyalar ichida oling!</h1>
<p class="mute">Telegram, Instagram, TikTok, WhatsApp va boshqa tarmoqlar uchun tayyor raqamlar. Tarmoq va davlatni tanlang, raqamni oling va kodni shu saytning o‘zida qabul qiling. Narxlar so‘mda.</p>
<a class="btn big-btn" href="/register">Hoziroq boshlash</a> <a class="btn dim big-btn" href="/login">Hisobga kirish</a>
<div class="stats"><div><b>So‘mda</b>Barcha narxlar</div><div><b>Darhol</b>Raqam va kod bir joyda</div><div><b>24/7</b>Avtomatik tizim</div></div></div>
<div class="card snowy list"><div class="row"><h2>✈ Telegram raqamlar</h2><span class="online">Online</span></div>
{% for c in rows[:5] %}<div class="item">{% if c|iso %}<img class="flag" src="https://flagcdn.com/w40/{{c|iso}}.png" alt="">{% else %}<span class="flag">🌐</span>{% endif %}<div><b>{{c.name}}</b><small>Telegram • Mavjud: {{c.stock}} ta</small></div><strong>{{'{:,.0f}'.format(price(c.price|float,'tg')|float).replace(',',' ')}} so‘m</strong><a class="btn" href="/register">Olish</a></div>{% else %}<p>Narxlar hozir yuklanmadi.</p>{% endfor %}</div></section>
<section id="tariflar" class="tab">{{ui.head()}}<div class="plans">{% for i,p in {1:('Start',50000,2),2:('Standart',70000,4),3:('Pro',100000,5)}.items() %}<div class="card snowy {{'best' if i==3}}">{{ui.plan(i,p)}}<a class="btn {{'dim' if i!=3}}" href="/login">Kirib sotib olish</a></div>{% endfor %}</div></section>
<section id="api" class="tab">{{ui.docs(request.url_root,true)}}</section>
<script>function tab(){const h=['tariflar','api'].includes(location.hash.slice(1))?location.hash.slice(1):'bosh';document.querySelectorAll('.tab').forEach(s=>s.hidden=s.id!=h);document.querySelectorAll('header .h').forEach(a=>a.classList.toggle('on',a.dataset.t==h));scrollTo(0,0)}addEventListener('hashchange',tab);tab()</script>{% endblock %}""",
"notes.html": r"""{% extends 'base.html' %}{% block body %}{% import '_ui.html' as ui %}
<h1>🔔 Xabarlar</h1>{% for n in rows %}<div class="card">{{n.text}}{% if not n.seen %} <b class="blue">(yangi)</b>{% endif %}</div>{% else %}<div class="card empty"><h2>Xabar yo‘q</h2></div>{% endfor %}{% endblock %}""",
"orders.html": r"""{% extends 'base.html' %}{% block body %}{% import '_ui.html' as ui %}
<h1>▤ Buyurtmalarim</h1><p class="mute">Xarid qilingan barcha raqamlaringiz: tarmoq, davlat, kod va holati.</p><div class="bar"><input class="find" data-t=".or" placeholder="🔍 Raqam, tarmoq yoki davlat"><a class="btn dim" href="/smm/orders">SMM buyurtmalari</a><a class="btn" href="/buy">＋ Yangi raqam</a></div>
{% for o in rows %}<div class="card or" data-n="{{(o.phone or '')|lower}} {{o.net|lower}} {{'telegram' if o.net=='tg'}} {{o.country|lower}}"><h2>{{o.phone or 'Raqam tayyorlanmoqda'}}</h2><p class="mute">{{'Telegram' if o.net=='tg' else o.net}}, {{o.country}}, {{ui.som(o.price)}}</p>{% if o.phone %}<button type="button" class="dim cp" data-v="{{o.phone}}">Raqamni nusxalash</button>{% endif %}
{% if o.status=='done' %}<div class="cost">{{o.code}}</div>{% if o.password %}2 bosqichli parol: <b>{{o.password}}</b>{% endif %}{% elif o.status=='wait' %}<form method="post" action="/orders/{{o.id}}">{{ui.csrf()}}<button>Kodni olish</button>{% if o.net!='tg' %} <button class="dim" name="cancel" value="1">Bekor qilish</button>{% endif %}</form>{% else %}<p>Bekor qilingan, pul qaytarildi.</p>{% endif %}</div>
{% else %}<div class="card empty"><em>📄</em><h2>Buyurtmalar topilmadi</h2><p class="mute">Siz hali birorta ham virtual raqam xarid qilmagansiz.</p><a class="btn" href="/buy">Birinchi raqamni olish</a></div>{% endfor %}{% endblock %}""",
"plans.html": r"""{% extends 'base.html' %}{% block body %}{% import '_ui.html' as ui %}{{ui.head()}}<div class="plans">{% for i,p in plans.items() %}<form method="post" class="card snowy {{'best' if i==3}}"><input type="hidden" name="csrf" value="{{session.csrf}}"><input type="hidden" name="plan" value="{{i}}">{{ui.plan(i,p)}}
{% if user.plan_until>now %}<b>{{'Faol tarif' if user.plan==i else 'Joriy tarif tugagach olinadi'}}</b>{% else %}<button class="{{'dim' if i!=3}}">Sotib olish</button>{% endif %}</form>{% endfor %}</div><p class="mute">Tarif narxi balansingizdan yechiladi.</p>{% endblock %}""",
"profile.html": r"""{% extends 'base.html' %}{% block body %}{% import '_ui.html' as ui %}
<div class="banner"><div><h1>👤 Profil va API kalit</h1><p class="mute">Shaxsiy ma’lumotlar, parol va ochiq API’ga ulanish uchun kalit.</p></div><a class="btn dim" href="/docs">📖 API hujjati</a></div><div class="two even">
<form method="post" class="card">{{ui.csrf()}}<h2>📱 Virtual raqam API</h2><p class="mute">Kalit orqali raqamlarni o‘z dasturingiz yoki botingizdan sotib olasiz. Narx va tarif chegirmangiz saytdagi bilan bir xil.</p><div class="row">API manzili <b>{{request.url_root}}api</b></div><div class="row">Kalit <b style="word-break:break-all">{{user.apikey or 'yaratilmagan'}}</b></div><p>{% if user.apikey %}<button type="button" class="dim cp" data-v="{{user.apikey}}">Nusxa</button> {% endif %}<button name="do" value="key">⊕ API kalit yaratish</button> {% if user.apikey %}<button class="dim" name="do" value="delkey">O‘chirish</button>{% endif %}</p></form>
<form method="post" class="card">{{ui.csrf()}}<h2>🚀 SMM xizmatlar API</h2><p class="mute">SMM xizmatlarini o‘z botingiz yoki panelingizdan buyurtma qilasiz. Kalit raqam API kalitidan alohida.</p><div class="row">API manzili <b>{{request.url_root}}api/v2</b></div><div class="row">Kalit <b style="word-break:break-all">{{user.smmkey or 'yaratilmagan'}}</b></div><p>{% if user.smmkey %}<button type="button" class="dim cp" data-v="{{user.smmkey}}">Nusxa</button> {% endif %}<button name="do" value="smmkey">⊕ SMM API kalit yaratish</button> {% if user.smmkey %}<button class="dim" name="do" value="delsmmkey">O‘chirish</button>{% endif %}</p></form>
<form method="post" class="card">{{ui.csrf()}}<h2>🛡 IP manzilga bog‘lash</h2><p class="mute">Kalit o‘g‘irlansa ham, begona IP’dan raqam olib bo‘lmasligi uchun kalitni serveringiz IP manziliga bog‘lang (ko‘pi bilan 5 ta).</p><label class="switch"><input type="checkbox" name="iplock" {{'checked' if user.iplock}}> IP cheklovi (tavsiya etiladi)</label><label>Ruxsat etilgan IP manzillar (vergul bilan)<input name="ips" value="{{user.ips}}" placeholder="Masalan: 203.0.113.10, 198.51.100.7"></label><p class="mute">Bo‘sh qoldirsangiz, getnum so‘rovi kelgan birinchi IP saqlanadi. Sizning joriy IP: {{request.remote_addr}}</p><button class="wide-btn dim" name="do" value="ip">💾 Saqlash</button></form>
<form method="post" class="card">{{ui.csrf()}}<h2>🪪 Shaxsiy ma’lumotlar</h2><p class="mute">Login: <b>{{user.login}}</b> (o‘zgartirib bo‘lmaydi)</p><label>To‘liq ism<span class="field"><input name="name" type="text" value="{{user.name}}" required></span></label><div class="bar"><label>Telefon raqam<span class="field"><input name="phone" type="tel" value="{{user.phone or ''}}"></span></label><label>Telegram username<span class="field"><input name="tg" type="text" value="{{user.tg or ''}}"></span></label></div><button class="wide-btn" name="do" value="info">💾 Saqlash</button></form>
<form method="post" class="card">{{ui.csrf()}}<h2>🔒 Parolni almashtirish</h2><label>Joriy parol<span class="field"><input name="old" type="password" value="" required><button type="button" class="eye" aria-label="Ko‘rsatish">👁</button></span></label><label>Yangi parol (kamida 8 belgi)<span class="field"><input name="new" type="password" value="" required><button type="button" class="eye" aria-label="Ko‘rsatish">👁</button></span></label><label>Yangi parolni takrorlang<span class="field"><input name="new2" type="password" value="" required><button type="button" class="eye" aria-label="Ko‘rsatish">👁</button></span></label><button class="wide-btn dim" name="do" value="pw">🔑 Parolni almashtirish</button></form></div>
<div class="card banner"><div><h2>% Tarif va hisob</h2><span class="mute">Balans: <b>{{ui.som(user.balance)}}</b> · {{'Tarif faol' if user.plan_until>now else 'Faol tarif yo‘q'}}</span></div><div><a class="btn dim" href="/topup">Hisobni to‘ldirish</a> <a class="btn" href="/plans">♕ Tariflar</a></div></div>{% endblock %}""",
"services.html": r"""{% extends 'base.html' %}{% block body %}
<h1>▦ Xizmatlar</h1><p class="mute">Kerakli xizmat turini tanlang.</p>
<div class="grid svc">
<a class="card pick" href="/smm"><span class="pick-i smm-i"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 17l6-6 4 4 8-9M15 6h6v6"/></svg></span><h2>SMM nakrutka</h2><span class="mute">Obunachi, like, ko‘rishlar va boshqa xizmatlar</span><b class="blue">Tarmoqni tanlash →</b></a>
<a class="card pick" href="/buy"><span class="pick-i num-i"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 2h10a2 2 0 012 2v16a2 2 0 01-2 2H7a2 2 0 01-2-2V4a2 2 0 012-2zM10 18h4"/></svg></span><h2>Virtual raqam</h2><span class="mute">Tarmoq va davlatni tanlang, kod shu saytda</span><b class="blue">Raqam olish →</b></a>
</div>{% endblock %}
""",
"smm.html": r"""{% extends 'base.html' %}{% block body %}{% import '_ui.html' as ui %}
{% macro logo(n) %}<span class="logo-t" style="background:{{n.color}}">{% if n.logo %}<img src="https://cdn.jsdelivr.net/npm/simple-icons@11.14.0/icons/{{n.logo}}.svg" alt="" onerror="this.replaceWith('{{n.name[0]}}')">{% else %}{{n.name[0]}}{% endif %}</span>{% endmacro %}
{% if not net %}<h1>🚀 SMM nakrutka</h1><p class="mute">Ijtimoiy tarmoqni tanlang.</p><div class="bar"><a class="btn dim" href="/services">← Xizmatlar</a><a class="btn dim" href="/smm/orders">SMM buyurtmalarim</a></div>
<div class="card">{% if nets %}<input class="find" data-t=".nt" placeholder="🔍 Tarmoqni qidirish…"><div class="grid">{% for n in nets %}<a class="tile nt" data-n="{{n.name|lower}}" href="/smm?net={{n.code}}">{{logo(n)}}<div><b>{{n.name}}</b><small>{{n.count}} ta xizmat</small></div>›</a>{% endfor %}</div>{% else %}<p>SMM xizmatlari hozircha yuklanmadi. Birozdan keyin qayta urinib ko‘ring.</p>{% endif %}</div>
{% elif not cat %}<h1>{{logo(net)}} {{net.name}}</h1><p class="mute">Kerakli bo‘limni tanlang.</p><div class="bar"><a class="btn dim" href="/smm">← Tarmoqlar</a><a class="btn dim" href="/smm/orders">SMM buyurtmalarim</a></div>
<div class="cats">{% for c in cats %}<a class="tile cat" href="/smm?net={{net.code}}&cat={{c.code}}"><i>{{c.icon}}</i><div><b>{{c.name}}</b><small>{{c.count}} ta xizmat</small></div>›</a>{% else %}<p>Xizmat topilmadi.</p>{% endfor %}</div>
{% else %}{% if cats|length==1 %}<h1>{{logo(net)}} {{net.name}}</h1><div class="bar"><a class="btn dim" href="/smm">← Tarmoqlar</a>{% else %}<h1>{{cat.icon}} {{cat.name}}</h1><p class="mute">{{net.name}} xizmatlari</p><div class="bar"><a class="btn dim" href="/smm?net={{net.code}}">← {{net.name}} bo‘limlari</a>{% endif %}<a class="btn dim" href="/smm/orders">SMM buyurtmalarim</a></div>
<div class="buy"><div class="card"><input class="find" data-t=".sv" placeholder="🔍 Xizmatni qidirish…"><div id="list" class="svlist">{% for cat,rows in groups.items() %}<h2>{{cat}}</h2>{% for s in rows %}<button type="button" class="tile co sv" data-n="{{(cat~' '~s.name~' '~s.id)|lower}}" data-id="{{s.id}}" data-name="{{s.name}}" data-type="{{s.type}}" data-rate="{{s.rate*s.mult}}" data-min="{{s.min}}" data-max="{{s.max}}"><div><b>{{s.name}}</b><small>ID {{s.id}}{% if s.type!='package' %}, {{s.min}} – {{s.max}}{% endif %} <strong>{{ui.som(s.unit)}}{{'' if s.type=='package' else ' / 1000'}}</strong></small></div></button>{% endfor %}{% endfor %}</div></div>
<form method="post" class="card order" id="f">{{ui.csrf()}}<input type="hidden" name="service"><input type="hidden" name="shown"><h2>🧾 Buyurtma</h2><p id="dn" class="mute">Xizmatni tanlang</p>
<label>Havola yoki username<input name="link" required maxlength="500" placeholder="https://…"></label>
<label id="qw">Miqdor<input name="quantity" type="number" inputmode="numeric"></label>
<label id="aw" hidden>Javob varianti raqami<input name="answer" type="number" min="1" max="20" value="1"></label>
<label id="cw" hidden>Izohlar (har biri yangi qatorda)<textarea name="comments" rows="5"></textarea></label>
<div class="row">Balansingiz <b>{{ui.som(user.balance)}}</b></div><div class="row">To‘lov summasi <b id="dp">—</b></div><button class="wide-btn" id="go" disabled>Xizmatni tanlang</button></form></div>
<script>const M={{markup}},$=i=>document.getElementById(i),f=$('f');let s;
function calc(){if(!s)return;const t=s.type,n=t=='custom comments'?f.comments.value.split('\n').filter(x=>x.trim()).length:t=='package'?1:+f.quantity.value;
const ok=t=='package'||(Number.isInteger(n)&&n>=+s.min&&n<=+s.max),raw=+s.rate*(t=='package'?1:n/1000)*(1+M/100),p=Math.max(1,Math.ceil(Math.round(raw*1e4)/1e4));
$('dp').textContent=ok?p.toLocaleString('ru')+' so‘m':'—';f.shown.value=p;$('go').disabled=!ok;$('go').textContent=ok?'Buyurtma berish':`Miqdor: ${s.min} – ${s.max}`}
document.querySelectorAll('.sv').forEach(e=>e.onclick=()=>{s=e.dataset;document.querySelectorAll('.sv').forEach(o=>o.classList.toggle('sel',o==e));f.service.value=s.id;$('dn').textContent=s.name;$('qw').hidden=s.type!='default'&&s.type!='poll';$('aw').hidden=s.type!='poll';$('cw').hidden=s.type!='custom comments';f.quantity.value=s.min;calc();if(innerWidth<901)f.scrollIntoView({behavior:'smooth'})});
f.oninput=calc;f.onsubmit=()=>$('go').disabled=true</script>{% endif %}{% endblock %}
""",
"smm_orders.html": r"""{% extends 'base.html' %}{% block body %}{% import '_ui.html' as ui %}
<h1>🚀 SMM buyurtmalarim</h1><div class="bar"><a class="btn dim" href="/orders">Raqam buyurtmalari</a><a class="btn" href="/smm">＋ Yangi buyurtma</a></div>
{% for o in rows %}<div class="card"><h2>#{{o.id}} {{o.name}}</h2><p class="mute" style="overflow-wrap:anywhere">{{o.link}}<br>Miqdor: {{o.quantity}}, narxi: {{ui.som(o.price)}}</p>
<b>{{ {'wait':'Bajarilmoqda','done':'Bajarildi','cancel':'Bekor qilindi, pul qaytarildi','partial':'Qisman bajarildi, qolgani qaytarildi','unknown':'Admin tekshirmoqda'}[o.status] }}</b>
{% if o.status=='wait' %}<form method="post" action="/smm/orders/{{o.id}}">{{ui.csrf()}}<button class="dim">Holatni yangilash</button></form>{% endif %}</div>
{% else %}<div class="card empty"><h2>Hali SMM buyurtma yo‘q</h2><a class="btn" href="/smm">Xizmat tanlash</a></div>{% endfor %}{% endblock %}
""",
"support.html": r"""{% extends 'base.html' %}{% block body %}{% import '_ui.html' as ui %}
<h1>🎧 Murojaat</h1><p class="mute">Savol, taklif yoki muammo bo‘lsa adminga yozing. Javob shu yerda ko‘rinadi.</p><div class="two"><form method="post" class="card" onsubmit="this.querySelector('button').disabled=true">{{ui.csrf()}}<h2>📝 Yangi murojaat</h2><label>Mavzu<input name="subject" maxlength="100" placeholder="Masalan: To‘lov tasdiqlanmadi" required></label><label>Xabar<textarea name="body" maxlength="3000" rows="7" placeholder="Muammoni batafsil yozing (buyurtma raqami, summa va h.k.)" required oninput="document.getElementById('n').textContent=this.value.length"></textarea></label><div class="mute" style="text-align:right"><span id="n">0</span> / 3000</div><button class="wide-btn">➤ Adminga yuborish</button></form>
<div class="card"><h2>🕘 Mening murojaatlarim</h2>{% for t in rows %}<div class="tk"><b>{{t.subject}}</b><p>{{t.body}}</p><p class="{{'blue' if t.reply else 'mute'}}">{{'Admin: '~t.reply if t.reply else 'Javob kutilmoqda'}}</p></div>{% else %}<div class="empty"><em>💬</em><h2>Murojaatlar yo‘q</h2><p class="mute">Birinchi murojaatni forma orqali yuboring.</p></div>{% endfor %}</div></div>{% endblock %}""",
"topup.html": r"""{% extends 'base.html' %}{% block body %}{% import '_ui.html' as ui %}
<div class="banner"><div><h1>💳 Hisobni to‘ldirish</h1><p class="mute">Quyidagi kartaga to‘lov qiling va chekni yuklang.</p></div><b class="btn dim money">Joriy balans: {{ui.som(user.balance)}}</b></div>
<div class="two"><div class="card"><h2>1. Karta rekvizitlari</h2><p class="mute">Istalgan to‘lov ilovasi (Click, Payme, Uzum, Paynet) orqali o‘tkazing:</p>{% set d=card|string|replace(' ','') %}<div class="bank"><i></i><b class="type">{{'HUMO' if d[:4]=='9860' else 'UZCARD' if d[:4] in ['8600','5614'] else 'BANK KARTASI'}}</b><div class="no">{% for k in range(0,d|length,4) %}{{d[k:k+4]}} {% endfor %}</div><button type="button" class="cp" data-v="{{d}}">Nusxa olish</button><small>KARTA EGASI</small><b>{{owner}}</b></div><p class="mute">Chek yuborilgach, administrator tekshirib hisobingizni to‘ldiradi. Minimal to‘lov: <b>1 000 so‘m</b>.</p></div>
<form method="post" enctype="multipart/form-data" class="card" onsubmit="this.querySelector('.wide-btn').disabled=true">{{ui.csrf()}}<h2>2. To‘lovni tasdiqlash</h2><p>To‘lov summasi (so‘mda):</p><p>{% for a in [5000,10000,25000,50000,100000] %}<button type="button" class="dim" onclick="this.form.sum.value={{a}}">{{'{:,}'.format(a).replace(',',' ')}}</button> {% endfor %}</p><input name="sum" type="number" min="1000" max="10000000" placeholder="Masalan: 15000" required><label class="drop">☁<b id="fn">Chek rasmini tanlash uchun bosing</b><small>JPG, PNG yoki WEBP (5 MB gacha)</small><input name="file" type="file" accept=".jpg,.jpeg,.png,.webp" required onchange="if(this.files[0])document.getElementById('fn').textContent=this.files[0].name"></label><button class="wide-btn">➤ To‘lov qildim, tasdiqlashga yuborish</button></form></div>
{% if rows %}<div class="card"><h2>To‘lovlar tarixi</h2><div class="scroll"><table>{% for t in rows %}<tr><td>{{ui.som(t.sum)}}<td>{{{'wait':'Kutilmoqda','done':'Tasdiqlandi','rejected':'Rad etildi'}[t.status]}}{% endfor %}</table></div></div>{% endif %}{% endblock %}""",
}

app.jinja_loader = DictLoader(TEMPLATES)


# ======================================================================
#  DIZAYN (CSS)
# ======================================================================

CSS = r""":root{--cap:url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A//www.w3.org/2000/svg%22%20viewBox%3D%220%200%20200%2016%22%20preserveAspectRatio%3D%22none%22%3E%3Cpath%20fill%3D%22%23fff%22%20d%3D%22M0%2011Q4%203%2018%205Q30%200%2048%205Q66%201%2082%205Q100%200%20118%205Q138%201%20154%205Q172%200%20186%205Q198%205%20200%2011Q188%2015%20174%2011Q160%2015%20140%2011Q120%2014%20100%2011Q80%2015%2060%2011Q40%2014%2022%2011Q8%2015%200%2011%22/%3E%3C/svg%3E") center/100% 100% no-repeat;--bg:#f3f6fc;--card:#fff;--ink:#111a2e;--mute:#5c6a82;--plum:#131c2e;--gold:#4f6cf5;--line:#dce3f0}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 "Plus Jakarta Sans",sans-serif}
h1,h2,.logo,.big{font-family:"Plus Jakarta Sans",sans-serif;line-height:1.2}h1{font-size:24px}h2{font-size:16px}a{color:inherit;text-decoration:none}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px;margin-bottom:16px}
.royal{background:var(--plum);color:#fff;border-bottom:5px solid var(--gold)}.big{font-size:30px;color:var(--gold)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:12px}.grid .card{margin:0}
input,select,textarea{color:var(--ink);width:100%;padding:11px;border:1px solid var(--line);border-radius:8px;font:inherit;margin:4px 0 10px;background:var(--card)}
button,.btn{display:inline-block;background:var(--gold);color:var(--ink);border:0;border-radius:8px;padding:10px 18px;font:700 14px "Plus Jakarta Sans",sans-serif;cursor:pointer}
.flash{color:#1c1230;background:#fff3d4;border-left:4px solid var(--gold);padding:12px;margin-bottom:14px}.mute{color:var(--mute)}
.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse}td,th{padding:9px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}
:root[data-theme=dark]{--bg:#0a0e18;--card:#111827;--ink:#f3f6ff;--mute:#94a3b8;--line:#253047}
button,.btn{color:#1c1230}.tools{position:fixed;top:8px;right:8px;z-index:3}.tools button{padding:5px 10px}
input[type=checkbox]{width:auto}pre{overflow-x:auto}
.snow i{position:fixed;top:-20px;z-index:5;border-radius:50%;background:#dbeafe;opacity:.7;pointer-events:none;animation:fall linear infinite}@keyframes fall{to{transform:translateY(105vh)}}
.nosnow .snow{display:none}@media(prefers-reduced-motion:reduce){.snow{display:none}}
:focus-visible{outline:3px solid var(--gold)}

.rest{display:flex;flex-direction:column;gap:4px}nav .more{display:none}
.flag{width:28px;height:20px;object-fit:cover;border-radius:3px;vertical-align:middle;margin-right:8px}
.co{cursor:pointer;text-align:left;width:100%;color:var(--ink);font-weight:400}.co:hover{border-color:var(--gold)}
dialog{background:var(--card);color:var(--ink);border:2px solid var(--gold);border-radius:18px;padding:24px;width:min(92vw,380px)}dialog::backdrop{background:#130c22cc}
.row{display:flex;justify-content:space-between;gap:12px;padding:8px 0;border-bottom:1px solid var(--line)}
.hero{padding:44px 28px}.hero h1{font-size:clamp(26px,5vw,46px);max-width:16em}
.steps{counter-reset:s}.steps .card::before{counter-increment:s;content:counter(s);display:block;font:600 34px "Plus Jakarta Sans",sans-serif;color:var(--gold)}

body{background:radial-gradient(circle at 8% 10%,#38bdf81c,transparent 35%),radial-gradient(circle at 95% 85%,#8b5cf622,transparent 35%),var(--bg);background-attachment:fixed;min-height:100vh}
[hidden]{display:none!important}.mute{color:var(--mute)}.blue{color:#4f8cf7}
button,.btn{color:#fff;background:linear-gradient(100deg,#3b82f6,#6366f1);border-radius:11px;box-shadow:0 8px 22px #4f6cf533}
.dim{background:var(--card);color:var(--ink);border:1px solid var(--line);box-shadow:none}.big-btn{padding:15px 30px;margin:8px 6px 0 0}
header{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:12px max(16px,calc(50% - 590px));max-width:100%}
.brand{display:flex;gap:10px;align-items:center;font-size:21px;font-weight:800;margin-right:14px}.brand b{color:#6b7cf6}.brand small{display:block;font-size:12px;color:var(--mute);line-height:1}
.brand em{position:relative;font-style:normal;color:#fff;background:linear-gradient(135deg,#3b82f6,#8b5cf6);border-radius:12px;width:46px;height:46px;display:grid;place-items:center}.brand em::after{content:"🎅";position:absolute;left:-9px;top:-11px;font-size:19px}
header .h{padding:10px 14px;border-radius:11px;font-weight:600}header .h.on{background:linear-gradient(100deg,#3b82f6,#6366f1);color:#fff}.gap{flex:1}.ico{background:var(--card);color:var(--ink);border:1px solid var(--line);box-shadow:none;padding:9px 14px}
.lights{display:flex;justify-content:space-between;overflow:hidden;border-top:1px solid #64748b88;height:22px}.lights i{flex:0 0 9px;height:15px;margin-top:3px;border-radius:50%;background:#f87171;animation:blink 2.4s infinite alternate}.lights i:nth-child(4n+2){background:#facc15;animation-delay:-.6s}.lights i:nth-child(4n+3){background:#34d399;animation-delay:-1.2s}.lights i:nth-child(4n){background:#60a5fa;animation-delay:-1.8s}@keyframes blink{to{opacity:.3}}
header~main{margin:0 auto!important;max-width:1180px;padding:36px 20px 70px}
.snowy,.big-btn,header .btn{position:relative}.snowy::before,.big-btn::before,header .btn::before,form button.wide-btn::before{content:"";position:absolute;left:2%;right:2%;top:-7px;height:15px;background:url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A//www.w3.org/2000/svg%22%20viewBox%3D%220%200%20200%2016%22%20preserveAspectRatio%3D%22none%22%3E%3Cpath%20fill%3D%22%23fff%22%20d%3D%22M0%2011Q4%203%2018%205Q30%200%2048%205Q66%201%2082%205Q100%200%20118%205Q138%201%20154%205Q172%200%20186%205Q198%205%20200%2011Q188%2015%20174%2011Q160%2015%20140%2011Q120%2014%20100%2011Q80%2015%2060%2011Q40%2014%2022%2011Q8%2015%200%2011%22/%3E%3C/svg%3E") center/100% 100% no-repeat;pointer-events:none}
.hero{display:grid;grid-template-columns:1.2fr 1fr;gap:60px;align-items:center}.hero h1{font-size:clamp(34px,4.6vw,56px);font-weight:800;margin:22px 0 14px}.grad{background:linear-gradient(90deg,#4f8cf7,#a855f7,#ec4899);-webkit-background-clip:text;background-clip:text;color:transparent}
.pill{display:inline-block;background:#3b82f622;color:#60a5fa;border-radius:30px;padding:7px 14px;font-weight:700;font-size:13px}
.stats{display:flex;flex-wrap:wrap;gap:28px;margin-top:40px;color:var(--mute);font-size:13px}.stats b{display:block;color:var(--ink);font-size:25px}
.list{padding:24px}.list .row{align-items:center}.online{color:#10b981;background:#10b9811f;border-radius:20px;padding:4px 14px;font-weight:700}
.item{display:flex;align-items:center;gap:12px;background:#8aa4d012;border:1px solid var(--line);border-radius:14px;padding:14px;margin-top:14px}.item div{flex:1;min-width:0}.item small{display:block;color:var(--mute)}.item strong{color:#10b981;white-space:nowrap}
.plans{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:26px;margin:28px 0}.plans .card{display:flex;flex-direction:column;align-items:stretch;padding:28px;text-align:left}.plans .pill{align-self:flex-start}.plans .btn,.plans button{text-align:center;margin-top:auto;padding:14px}.best{border:2px solid #3b82f6}
.cost{font-size:32px;font-weight:800;margin:8px 0}.cost small{font-size:14px;font-weight:400;color:var(--mute)}.plans ul{list-style:none;padding:14px 0;border-top:1px solid var(--line)}.plans li{margin:12px 0}.plans li::before{content:"✓ ";color:#10b981}
.code{border:1px solid var(--line);border-radius:14px;margin:18px 0;overflow:hidden}.code>div{display:flex;justify-content:space-between;align-items:center;padding:10px 16px;background:#8aa4d018;font-weight:700}.code pre{margin:0;padding:18px}.copy{background:var(--card);color:var(--ink);border:1px solid var(--line);box-shadow:none;padding:6px 12px}
.auth{max-width:510px;margin:20px auto;text-align:center;padding:36px}.auth.reg{max-width:700px}.badge{width:70px;height:70px;margin:auto;border-radius:16px;background:linear-gradient(135deg,#3b82f6,#8b5cf6);display:grid;place-items:center;font-size:32px}
.fields{text-align:left;display:grid;gap:12px;font-weight:700}.reg .fields{grid-template-columns:1fr 1fr}.field{display:flex;position:relative}.field input{padding:15px}.eye{position:absolute;right:6px;top:11px;background:none;box-shadow:none;padding:6px}.wide-btn{width:100%;padding:16px;margin:12px 0;position:relative}
@media(max-width:800px){.hero,.reg .fields{grid-template-columns:1fr}.hero{gap:30px}.gap{flex-basis:100%}.auth{padding:24px 16px}.item{flex-wrap:wrap}}

header~main{width:100%}.tools{display:none}header .h{font-size:14px;padding:10px 9px}header sup{color:#fff;background:#ef4444;border-radius:9px;padding:0 5px}.money{color:#10b981}.who{display:flex;gap:10px;align-items:center}.who i{font-style:normal;background:#6366f1;color:#fff;border-radius:6px;padding:2px 8px;margin-right:6px}
main .card{position:relative}main .card::before{content:"";position:absolute;left:2%;right:2%;top:-7px;height:15px;background:var(--cap);pointer-events:none}
main h1{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.banner{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}.card.banner{background:linear-gradient(110deg,#3b82f62b,#8b5cf61f),var(--card);padding:26px}.tree{font-size:64px}
.clock{display:flex;gap:10px}.clock div{border:1px solid var(--line);border-radius:12px;padding:10px;min-width:66px;text-align:center;font-size:12px}.clock b{display:block;font-size:24px}
.stat{display:flex;align-items:center;gap:14px}.stat h2{margin:4px 0}.stat em,.empty em{font-style:normal;font-size:24px;width:54px;height:54px;border-radius:13px;background:#3b82f622;display:grid;place-items:center;flex:none}.grid{margin-bottom:18px}.wide3{grid-template-columns:repeat(auto-fit,minmax(280px,1fr))}
.tile{display:flex;align-items:center;gap:12px;background:#8aa4d012;color:var(--ink);border:1px solid var(--line);border-radius:14px;padding:14px;text-align:left;box-shadow:none;font-weight:400}.tile div{flex:1;min-width:0}.tile small{display:block;color:var(--mute);margin-top:4px}.tile strong{color:#10b981;float:right}.tile:hover,.tile.sel{border-color:#3b82f6}.tile.sel{box-shadow:0 0 0 2px #3b82f6}
.logo-t{width:54px;height:54px;border-radius:13px;display:grid;place-items:center;color:#fff;font-weight:800;flex:none}.logo-t img{width:30px;height:30px;filter:brightness(0) invert(1)}.num{font-style:normal;background:#4f6cf5;color:#fff;border-radius:10px;padding:5px 13px;margin-right:8px}
.bar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:12px}.bar>input,.bar>label{flex:1;margin:0;min-width:180px}.bar>select{width:auto;margin:0}
.buy{display:grid;grid-template-columns:2fr 1fr;gap:18px;align-items:start}.buy #list{max-height:560px;overflow:auto;grid-template-columns:repeat(auto-fill,minmax(200px,1fr))}.order{position:sticky;top:10px}button:disabled{opacity:.55;cursor:default}
.two{display:grid;grid-template-columns:1.4fr 1fr;gap:18px;align-items:start}.two.even{grid-template-columns:1fr 1fr}.two label{display:block;font-weight:700}.tk{border-bottom:1px solid var(--line);padding:10px 0;overflow-wrap:anywhere}
.empty{text-align:center;padding:40px 20px}.empty em{margin:auto}
.bank{background:linear-gradient(125deg,#1e3a8a,#3b82f6 55%,#8b5cf6);color:#fff;border-radius:18px;padding:24px;max-width:400px;aspect-ratio:1.586;display:flex;flex-direction:column}.bank i{width:44px;height:33px;border-radius:7px;background:linear-gradient(135deg,#fde68a,#f59e0b)}.bank .type{align-self:flex-end;margin-top:-30px}.bank .no{font:700 clamp(16px,5vw,23px) monospace;letter-spacing:2px;margin:auto 0 8px}.bank .cp{align-self:flex-start;background:#fff3;box-shadow:none;padding:5px 12px}.bank small{margin-top:auto;opacity:.75}
.drop{display:block;text-align:center;border:2px dashed var(--line);border-radius:14px;padding:22px;cursor:pointer}.drop b,.drop small{display:block}
.switch input{appearance:none;width:44px;height:24px;border-radius:20px;background:#64748b;vertical-align:middle;margin:0 8px 0 0;padding:0;cursor:pointer;position:relative}.switch input::after{content:"";position:absolute;width:18px;height:18px;border-radius:50%;background:#fff;top:2px;left:2px}.switch input:checked{background:#10b981}.switch input:checked::after{left:22px}
.wide-btn.dim{background:var(--card);color:var(--ink)}
footer{border-top:10px solid #e8effc;border-radius:50% 50% 0 0/14px 14px 0 0;text-align:center;padding:26px 16px;color:var(--mute);position:relative;margin-top:30px}footer a{margin:0 10px;display:inline-block}.trees{position:absolute;right:5%;bottom:100%;font-size:34px}
@media(max-width:900px){.buy,.two,.two.even{grid-template-columns:1fr}.order{position:static}header{flex-wrap:wrap}.gap{flex-basis:100%}}
@media(max-width:600px){header .h{font-size:12px;padding:6px}.clock div{min-width:56px}}
header{padding-left:max(12px,calc(50% - 700px));padding-right:max(12px,calc(50% - 700px));gap:6px}header .brand{margin-right:4px}
.drop{position:relative}.drop input{position:absolute;inset:0;opacity:0;cursor:pointer;margin:0}
main .card.ny{display:flex;align-items:center;gap:24px;flex-wrap:wrap;padding:24px 28px;color:#fff;border-color:#4f8cf766;background:linear-gradient(105deg,#12386a,#1b1f4b 45%,#1f1a3d 72%,#3a1f42)}
.xmas{width:110px;height:132px;flex:none}.ny-t{flex:1;min-width:230px}.ny-t>span{display:inline-block;border:1px solid #38bdf866;background:#38bdf822;color:#7dd3fc;border-radius:30px;padding:4px 14px;font-weight:800;font-size:14px}
.ny-t h2{font-size:24px;font-weight:800;margin:10px 0 4px}.ny-t p{margin:0;color:#cbd5e1}
.ny .clock div{position:relative;width:74px;padding:16px 4px 12px;background:#0f172a99;border-color:#38bdf844;color:#a5b4cf;font-weight:800;font-size:11px}
.ny .clock div::before{content:"";position:absolute;left:6px;right:6px;top:-5px;height:13px;background:var(--cap)}
.ny .clock b{font:800 28px ui-monospace,Consolas,monospace;color:#fff;font-variant-numeric:tabular-nums;margin-bottom:4px}
@media(max-width:600px){.xmas{width:70px;height:84px}.ny .clock div{width:64px}}

/* === Namuna rasmdagi o'lcham === */
header~main{max-width:1270px;padding:26px 20px 60px}
header{padding:10px max(12px,calc(50% - 643px))}
header .brand{font-size:19px}.brand em{width:42px;height:42px}
main .card{padding:18px 20px;margin-bottom:18px}
main h1{font-size:26px;font-weight:800;margin:8px 0}
main .card.banner{padding:22px 24px}
main .card.ny{padding:14px 24px;gap:20px}
.xmas{width:82px;height:96px}
.ny-t>span{font-size:12px;padding:3px 12px}
.ny-t h2{font-size:19px;margin:8px 0 2px}.ny-t p{font-size:14px}
.clock{gap:10px}.ny .clock div{width:58px;padding:11px 2px 9px;font-size:10px}
.ny .clock b{font-size:21px;margin-bottom:2px}
.grid{gap:18px}main .grid .card{margin:0}
.stat em{width:48px;height:48px;font-size:22px}
.stat h2{font-size:18px;margin:2px 0}

/* === Yorqin ranglar (qorong'i rejim) === */
:root[data-theme=dark]{--card:#0f1523;--line:#232e47;--mute:#a3b1c9}
:root[data-theme=dark] body{background:radial-gradient(circle at 0 12%,#0ea5e933,transparent 38%),radial-gradient(circle at 100% 80%,#8b5cf633,transparent 40%),#0a0e18;background-attachment:fixed}
:root[data-theme=dark] .card.banner{background:linear-gradient(105deg,#173a6b,#181f4a 50%,#2a1d48);border-color:#3b82f666}
:root[data-theme=dark] main .card.ny{background:linear-gradient(105deg,#12386a,#1c1f50 45%,#261c48 70%,#4a1f45);border-color:#4f8cf788}
.blue{color:#3b8bff}.money{color:#14d995}
.grid:not(.wide3)>.stat:nth-child(1) em,.wide3>.stat:nth-child(1) em{background:#3b82f638;color:#60a5fa}
.grid:not(.wide3)>.stat:nth-child(2) em,.wide3>.stat:nth-child(2) em{background:#f59e0b38;color:#fbbf24}
.grid:not(.wide3)>.stat:nth-child(3) em{background:#8b5cf640;color:#a78bfa}
.grid:not(.wide3)>.stat:nth-child(4) em{background:#ec489940;color:#f472b6}
.wide3>.stat:nth-child(3) em{background:#10b98138;color:#34d399}

@media(max-width:600px){.xmas{width:64px;height:76px}.ny .clock div{width:56px}.clock{gap:6px}}
.grid:not(.wide3):has(>.stat){grid-template-columns:repeat(auto-fit,minmax(240px,1fr))}
.lights i{box-shadow:0 0 10px 1px currentColor;color:#f87171}.lights i:nth-child(4n+2){color:#facc15}.lights i:nth-child(4n+3){color:#34d399}.lights i:nth-child(4n){color:#60a5fa}
@keyframes blink{to{opacity:.6}}

/* === Menyu bitta qatorda: profil doim o'ngda === */
header .who a{display:flex;align-items:center;max-width:190px;overflow:hidden;text-overflow:ellipsis}
@media(min-width:901px){header{flex-wrap:nowrap;white-space:nowrap}header .gap{flex:1 1 0;min-width:0}header>*{flex-shrink:0}}
@media(min-width:901px) and (max-width:1480px){header{gap:4px;padding-left:10px;padding-right:10px}header .h{font-size:13px;padding:8px 6px}header .btn{padding:8px 9px;font-size:13px}header .brand{font-size:17px;gap:7px}.brand small{display:none}header .who a{max-width:120px}}
@media(min-width:901px) and (max-width:1150px){header{gap:2px}header .h{font-size:12px;padding:7px 4px}header .btn{padding:7px 6px;font-size:12px}.brand em{width:34px;height:34px}header .brand{font-size:15px}header .who{gap:6px}header .who a{font-size:0}header .who i{font-size:12px;margin:0}}

/* === Xizmatlar va SMM === */
.svc{grid-template-columns:repeat(auto-fit,minmax(280px,1fr));margin-top:20px}
main .card.pick{display:flex;flex-direction:column;align-items:flex-start;gap:8px;padding:28px}.pick:hover{border-color:#3b82f6}.pick h2{margin:8px 0 0;font-size:22px}
.pick-i{width:72px;height:72px;border-radius:18px;display:grid;place-items:center}.pick-i svg{width:38px;height:38px;fill:none;stroke:#fff;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.smm-i{background:linear-gradient(135deg,#ec4899,#8b5cf6)}.num-i{background:linear-gradient(135deg,#3b82f6,#06b6d4)}
.svlist{max-height:620px;overflow:auto;padding:2px}.svlist .tile{display:flex;margin-bottom:8px}.svlist h2{margin:16px 0 8px}
main h1 .logo-t{width:44px;height:44px}
.cats{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px}.cats .tile{background:var(--card);padding:16px}.cat i{font-style:normal;font-size:24px;width:48px;height:48px;border-radius:13px;background:#3b82f626;display:grid;place-items:center;flex:none}

/* === AI yordamchi === */
#ai-btn{position:fixed;right:20px;bottom:20px;z-index:30;width:60px;height:60px;border-radius:50%;padding:0;display:grid;place-items:center;background:#4f39f6;border:2px solid #8b9cf9;box-shadow:0 8px 28px #4f39f688}
#ai-btn svg{width:28px;height:28px;fill:#fff}
#ai{position:fixed;right:20px;bottom:92px;z-index:30;width:min(360px,calc(100vw - 24px));height:min(480px,calc(100dvh - 120px));display:flex;flex-direction:column;background:var(--card);border:1px solid var(--line);border-radius:18px;box-shadow:0 20px 60px #0008;overflow:hidden}
.ai-head{display:flex;justify-content:space-between;align-items:center;padding:12px 16px;background:linear-gradient(100deg,#3b82f6,#4f39f6);color:#fff}
.ai-head button{background:none;box-shadow:none;padding:4px 8px}
#ai-log{flex:1;overflow:auto;padding:12px;display:flex;flex-direction:column;gap:8px}
#ai-log p{margin:0;padding:10px 13px;border-radius:14px;max-width:85%;white-space:pre-wrap;overflow-wrap:anywhere}
#ai-log .a{background:#8aa4d01f;align-self:flex-start}#ai-log .u{background:#4f39f6;color:#fff;align-self:flex-end}
.ai-send{display:flex;gap:8px;padding:10px;border-top:1px solid var(--line)}.ai-send input{margin:0}

/* === Telegram Mini App === */
.tabs{position:fixed;left:0;right:0;bottom:0;z-index:25;display:flex;background:var(--card);border-top:1px solid var(--line);padding:6px 4px calc(6px + env(safe-area-inset-bottom,0px))}
.tabs a{flex:1;text-align:center;font-size:11px;color:var(--mute);text-decoration:none}.tabs i{display:block;font-style:normal;font-size:20px}.tabs a.on{color:#3b8bff}
.tgapp body{padding-bottom:76px}.tgapp footer,.tgapp .lights{display:none}.tgapp header .h:not([href="/admin"]),.tgapp header .who{display:none}.tgapp header{flex-wrap:nowrap}.tgapp header .gap{flex:1}
.tgapp header .brand small{display:none}.tgapp #ai-btn{bottom:80px;width:50px;height:50px}.tgapp #ai{bottom:140px;height:min(420px,calc(100dvh - 160px))}
.tgapp header{gap:6px;padding-left:10px;padding-right:10px}.tgapp header .ico:nth-of-type(2){display:none}.tgapp header .money{white-space:nowrap;padding:8px 10px;font-size:13px}.tgapp header .brand{font-size:16px}
"""


# ======================================================================
#  ISHGA TUSHIRISH
# ======================================================================

if __name__ == "__main__":
    from waitress import serve
    threading.Thread(target=worker, daemon=True).start()
    if os.getenv("ADMIN_PASS", "ikromjon2010") == "ikromjon2010":
        log.warning("Admin paroli oddiy. Admin panelga kirib Profil orqali almashtiring.")
    prepare()
    if TOKEN:
        threading.Thread(target=run, daemon=True).start()
    log.info("RoyalSMS: http://127.0.0.1:%s", os.getenv("PORT", "5000"))
    serve(app, host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
