"""Admin panel: statistika, cheklar, foydalanuvchilar, buyurtmalar, murojaatlar, sozlamalar"""
import time
from functools import wraps
from flask import request, render_template, abort, send_from_directory, g
from werkzeug.security import generate_password_hash
import upstream
from config import UPLOADS
from core import app, login_required, back
from db import q, note, setting, plans
from ops import log
from upstream import ok

PER_PAGE = 30


def admin_only(f):
    @wraps(f)
    @login_required
    def w(*a, **k):
        if not g.user["admin"]:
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
    r = upstream.api("balance")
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
