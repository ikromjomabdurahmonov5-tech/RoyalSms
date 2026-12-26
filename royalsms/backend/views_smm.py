"""Xizmatlar va SMM sahifalari"""
from flask import request, render_template, redirect, g
import smm
from core import app, login_required, back
from db import q


@app.route("/services")
@login_required
def service_menu():
    return render_template("services.html")


@app.route("/smm", methods=["GET", "POST"])
@login_required
def smm_page():
    if request.method == "POST":
        f = request.form
        _, err = smm.purchase(g.user["id"], f.get("service"), f.get("link"), f.get("quantity", type=int),
                              f.get("comments"), f.get("shown", ""), f.get("answer", type=int))
        if err:
            return back(err, "/topup" if "Balans" in err else request.full_path)
        return back("Buyurtma qabul qilindi.", "/smm/orders")
    nets, mult = smm.networks(), smm.multiplier()
    net = next((n for n in nets if n["code"] == request.args.get("net")), None)
    cats = smm.groups(net["code"]) if net else []
    cat = next((c for c in cats if c["code"] == request.args.get("cat")), None)
    if len(cats) == 1:          # bitta bo‘lim bo‘lsa, menyusiz to‘g‘ridan-to‘g‘ri xizmatlar
        cat = cats[0]
    groups = {}
    if cat and mult is not None:
        for s in smm.services():
            if s["net"] == net["code"] and s["group"] == cat["code"]:
                unit = smm.price(s, 1000, mult)
                groups.setdefault(s["category"] or net["name"], []).append(dict(s, unit=unit, mult=mult))
    return render_template("smm.html", nets=nets if mult is not None else [], net=net, groups=groups, cats=cats, cat=cat,
                           markup=float(smm.setting("smm_markup")))


@app.route("/smm/orders")
@app.route("/smm/orders/<int:oid>", methods=["POST"])
@login_required
def smm_orders(oid=None):
    if oid:
        o = q("SELECT * FROM smm_orders WHERE id=? AND user_id=? AND status='wait'", (oid, g.user["id"]), True)
        if o:
            smm.check(o)
        return redirect("/smm/orders")
    return render_template("smm_orders.html", rows=q("SELECT * FROM smm_orders WHERE user_id=? ORDER BY id DESC LIMIT 100", (g.user["id"],)))
