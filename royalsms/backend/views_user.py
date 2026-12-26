"""Foydalanuvchi sahifalari"""
import math, secrets, sqlite3, time, uuid
from flask import request, session, redirect, flash, abort, send_from_directory, render_template, g
from werkzeug.security import generate_password_hash, check_password_hash
import upstream
from config import UPLOADS
from core import app, login_required, back
from db import plans, q, note, setting
from services import sale, check, purchase
from upstream import ok, networks, countries


@app.route("/")
def home():
    if not g.user: return render_template("landing.html", rows=countries("tg")[:6])
    return render_template("home.html", recent=q("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 5", (g.user["id"],)), plan=plans()[g.user["plan"]][0] if g.user["plan_until"] > time.time() else "yo‘q", count=q("SELECT COUNT(*) n FROM orders WHERE user_id=?", (g.user["id"],), True)["n"])

@app.route("/buy", methods=["GET", "POST"])
@login_required
def buy():
    nets = networks()
    net = request.args.get("net", "tg")
    if net not in dict(nets): net = "tg"
    rows = countries(net)
    if request.method == "POST":
        c = next((c for c in rows if str(c["code"]) == request.form["code"]), None)
        if not c: return back("Bu davlatda raqam qolmadi.", request.full_path)
        _, err = purchase(net, c, request.form["shown"])
        if err: return back(err, "/topup" if "Balans" in err else request.full_path)
        return back("Raqam olindi.", "/orders")
    return render_template("buy.html", nets=nets, net=net, rows=rows)

@app.route("/orders")
@app.route("/orders/<int:oid>", methods=["POST"])
@login_required
def orders(oid=None):
    if oid:
        o = q("SELECT * FROM orders WHERE id=? AND user_id=? AND status='wait'", (oid, g.user["id"]), True)
        if o: check(o, "cancel" in request.form)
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
