"""Ochiq API"""
import math, secrets, sqlite3, time, uuid
from flask import request, session, redirect, flash, abort, send_from_directory, render_template, g
from werkzeug.security import generate_password_hash, check_password_hash
import upstream
from config import PLANS, UPLOADS
from core import app, login_required, back
from db import q, note, setting
from services import sale, check, purchase
from upstream import ok, networks, countries


hits = {}

@app.route("/api", methods=["GET", "POST"])
def public_api():
    v = request.values
    def err(m, code=400): return {"status": "error", "error": m}, code
    key = request.headers.get("X-API-Key") or v.get("key")
    u = q("SELECT * FROM users WHERE apikey=? AND blocked=0", (key,), True) if key else None
    if not u: return err("Kalit noto‘g‘ri", 401)
    recent = [t for t in hits.get(u["id"], []) if time.time() - t < 60]
    if len(recent) >= 60: return err("So‘rovlar ko‘p", 429)
    hits[u["id"]] = recent + [time.time()]
    g.user, act, ip = u, v.get("action"), request.remote_addr
    if u["iplock"]:
        ips = [x for x in u["ips"].split(",") if x]
        if not ips and act == "getnum":
            q("UPDATE users SET ips=? WHERE id=?", (ip, u["id"]))
        elif ips and ip not in ips: return err("IP ruxsat etilmagan", 403)
    if act == "balance": return {"status": "ok", "balance": u["balance"], "currency": "UZS"}
    if act == "networks": return {"status": "ok", "networks": [{"code": c, "name": n} for c, n in networks()]}
    net = v.get("network", "tg")
    if act in ("countries", "getnum"):
        if net not in dict(networks()): return err("Tarmoq topilmadi")
        rows = countries(net)
        if act == "countries":
            return {"status": "ok", "countries": [{"code": c["code"], "name": c["name"], "stock": c["stock"], "price": sale(float(c["price"]), net)} for c in rows]}
        c = next((c for c in rows if str(c["code"]) == v.get("code")), None)
        if not c: return err("Raqam yo‘q")
        limit = v.get("max_price", type=float)
        if limit is not None and sale(float(c["price"]), net) > limit: return err("Narx max_price dan yuqori")
        oid, e = purchase(net, c)
        if e: return err(e)
        o = q("SELECT * FROM orders WHERE id=?", (oid,), True)
        return {"status": "ok", "order_id": oid, "phone": o["phone"], "price": o["price"]}
    if act in ("getsms", "cancel"):
        sql = "SELECT * FROM orders WHERE id=? AND user_id=?"
        args = (v.get("order_id", type=int), u["id"])
        o = q(sql, args, True)
        if not o: return err("Buyurtma topilmadi", 404)
        if act == "cancel" and o["net"] == "tg": return err("Telegram raqami bekor qilinmaydi")
        if o["status"] == "wait": check(o, act == "cancel")
        o = q(sql, args, True)
        return {"status": "ok", "state": o["status"], "phone": o["phone"], "sms": o["code"], "password": o["password"]}
    return err("Noma’lum action")
