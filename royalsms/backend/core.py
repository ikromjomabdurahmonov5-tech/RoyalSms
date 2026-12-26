"""Flask ilovasi va umumiy tekshiruvlar"""
import os, secrets, time
from functools import wraps
from flask import Flask, request, session, redirect, flash, abort, g
from config import FRONTEND
from flags import iso
from ops import log
from db import q, init, setting
from services import sale

init()
app = Flask(__name__, template_folder=f"{FRONTEND}/templates", static_folder=f"{FRONTEND}/static")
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
