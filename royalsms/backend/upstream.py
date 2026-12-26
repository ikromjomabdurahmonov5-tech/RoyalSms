"""numbers.net.uz API"""
import time, requests
from config import API_KEY


def api(action, **p):
    try:
        r = requests.post("https://numbers.net.uz/api", headers={"X-API-Key": API_KEY}, data={"action": action, **p}, timeout=20).json()
        return r if isinstance(r, dict) else None
    except (requests.RequestException, ValueError):
        return None

def ok(r): return bool(r) and r.get("status") == "ok"

cache = {}

def cached(key, fn):
    if key not in cache or time.time() - cache[key][0] > 60:
        val = fn()
        if not val: return val
        cache[key] = (time.time(), val)
    return cache[key][1]

def items(x): return list(x.values()) if isinstance(x, dict) else (x or [])

def networks():
    r = cached("nets", lambda: (lambda x: x if ok(x) else None)(api("networks")))
    others = [(n["code"], n["name"]) for n in items((r or {}).get("networks")) if n["code"].lower() not in ("tg", "telegram")]
    return [("tg", "Telegram")] + others

def countries(net):
    def load():
        r = api("countries") if net == "tg" else api("net_countries", network=net)
        return items(r.get("countries")) if ok(r) else None
    rows = [c for c in cached("c:" + net, load) or [] if c.get("stock")]
    return sorted(rows, key=lambda c: float(c["price"]))
