"""SMM nakrutka: panel API v2 (locksmm.com), narx, buyurtma va holatni tekshirish"""
import math, os, re, time, unicodedata
import requests
import config  # noqa: F401  (.env faylini yuklaydi)
from db import q, note, setting
from ops import log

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


def api(action, **p):
    if not configured():
        return None
    try:
        return requests.post(os.getenv("SMM_API_URL"), data={"key": os.getenv("SMM_API_KEY"), "action": action, **p},
                             headers={"User-Agent": "RoyalSms/1.0"}, timeout=30).json()
    except (requests.RequestException, ValueError):
        return None


def cached(key, seconds, load):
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
        r = api("balance")
        return str(r.get("currency") or "UZS") if isinstance(r, dict) and "balance" in r else None

    cur = cached("currency", 600, load)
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


def groups(net):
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
        r = api("services")
        return parse(r) if isinstance(r, list) else None
    return cached("services", 600, load) or []


def networks():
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


def purchase(uid, sid, link, quantity, comments, shown, answer=None):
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
    r = api("add", service=sid, link=link, **extra)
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


def check(o):
    r = api("status", order=o["ext"])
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
        check(o)
