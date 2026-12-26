"""Kirish va ro'yxatdan o'tish"""
import math, secrets, sqlite3, time, uuid
from flask import request, session, redirect, flash, abort, send_from_directory, render_template, g
from werkzeug.security import generate_password_hash, check_password_hash
import upstream
from config import PLANS, UPLOADS
from core import app, login_required, back
from db import q, note, setting
from services import sale, check, purchase
from ops import log
from upstream import ok, networks, countries


fails = {}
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
            n, t = fails.get(ip, (0, 0))
            if n >= 5 and time.time() - t < 300: return back("Juda ko‘p urinish. 5 daqiqa kuting.")
            u = q("SELECT * FROM users WHERE login=?", (login,), True)
            if not u or not check_password_hash(u["pw"], pw):
                fails[ip] = (n + 1 if time.time() - t < 300 else 1, time.time())
                log.warning("Xato kirish: login=%s ip=%s", login[:40], ip)
                return back("Login yoki parol xato.")
            fails.pop(ip, None)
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
