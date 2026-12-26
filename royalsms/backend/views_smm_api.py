"""Foydalanuvchilar uchun SMM API (standart panel formati): /api/v2"""
import time
from flask import request, jsonify
import smm
from core import app
from db import q

hits = {}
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
    recent = [t for t in hits.get(u["id"], []) if time.time() - t < 60]
    if len(recent) >= 60:
        return err("So‘rovlar ko‘p", 429)
    hits[u["id"]] = recent + [time.time()]
    ips = [x for x in u["ips"].split(",") if x]
    if u["iplock"] and ips and request.remote_addr not in ips:
        return err("IP ruxsat etilmagan", 403)
    action = v.get("action")

    if action == "balance":
        return jsonify({"balance": str(u["balance"]), "currency": "UZS"})

    if action == "services":
        mult = smm.multiplier()
        if mult is None:
            return err("Xizmatlar vaqtincha mavjud emas")
        markup = 1 + float(smm.setting("smm_markup")) / 100
        return jsonify([{"service": int(s["id"]) if s["id"].isdigit() else s["id"], "name": s["name"],
                         "type": s["type"].title(), "category": s["category"],
                         "rate": str(round(s["rate"] * mult * markup, 4)),
                         "min": str(s["min"]), "max": str(s["max"])} for s in smm.services()])

    if action == "add":
        oid, problem = smm.purchase(u["id"], v.get("service"), v.get("link"), v.get("quantity", type=int),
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
            smm.check(o)
            o = find(o["id"])
        return jsonify(order_info(o))

    return err("Noma’lum action")
