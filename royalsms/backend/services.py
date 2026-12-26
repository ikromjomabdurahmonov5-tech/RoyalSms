"""Narx, buyurtma va pul mantiqi"""
import math, secrets, sqlite3, time, uuid
from flask import g
import smm
import upstream
from ops import log, backup
from db import plans, q, note, setting
from upstream import ok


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

def check(o, cancel=False):
    tg = o["net"] == "tg"
    r = upstream.api("getsms", hash=o["hash"]) if tg else upstream.api("net_getsms", order_id=o["ext"])
    if r is None or "retry_after" in r: return
    if r.get("phone"): q("UPDATE orders SET phone=? WHERE id=?", (r["phone"], o["id"]))
    if r.get("sms"):
        if q("UPDATE orders SET status='done',code=?,password=? WHERE id=? AND status='wait'", (str(r["sms"]), r.get("password") or "", o["id"])) :
            note(o["user_id"], f"{o['phone'] or r.get('phone', '')} raqamiga kod keldi.")
            if not tg: upstream.api("net_finish", order_id=o["ext"])
        return
    late = time.time() - o["created"] >= 7200
    if tg:
        if late: refund(o)
        return
    if (upstream.api("net_order", order_id=o["ext"]) or {}).get("state") == "cancelled":
        refund(o)
    elif late or cancel:
        x = upstream.api("net_cancel", order_id=o["ext"])
        if ok(x) and x.get("refunded"): refund(o)

def worker():
    while True:
        try:
            backup()
            for o in q("SELECT * FROM orders WHERE status='wait' ORDER BY RANDOM() LIMIT 25"):
                check(o)
            smm.check_all()
        except Exception as e:
            log.exception("Fon tekshiruvida xato: %s", e)
        time.sleep(60)

def purchase(net, c, shown=None):
    price, uid = sale(float(c["price"]), net), g.user["id"]
    if shown is not None and str(price) != shown: return None, "Narx o‘zgardi, qaytadan tanlang."
    if not q("UPDATE users SET balance=balance-? WHERE id=? AND balance>=?", (price, uid, price)):
        return None, "Balans yetarli emas."
    r = upstream.api("getnum", code=c["code"], max_price=c["price"]) if net == "tg" else upstream.api("net_getnum", network=net, country=c["code"], max_price=c["price"])
    if not r or r.get("status") == "error" or not r.get("order_id"):
        q("UPDATE users SET balance=balance+? WHERE id=?", (price, uid))
        log.error("Xarid xatosi: user=%s net=%s javob=%s", uid, net, r)
        return None, "Raqam olinmadi, pul qaytarildi."
    return q("INSERT INTO orders(user_id,ext,hash,net,country,phone,price,cost,status,created) VALUES(?,?,?,?,?,?,?,?,'wait',?)",
             (uid, str(r["order_id"]), r.get("hash", ""), net, c["name"], r.get("phone", ""), price, float(r.get("price") or c["price"]), int(time.time()))), None
