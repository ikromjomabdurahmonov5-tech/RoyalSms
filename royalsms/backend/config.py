"""Sozlamalar"""
import os

BACKEND = os.path.dirname(os.path.abspath(__file__))
FRONTEND = os.path.join(os.path.dirname(BACKEND), "frontend")
BASE = os.getenv("DATA_DIR") or os.path.join(BACKEND, "data")   # .env, baza, cheklar, loglar
os.makedirs(BASE, exist_ok=True)
if os.path.exists(f"{BASE}/.env"):
    for line in open(f"{BASE}/.env", encoding="utf-8"):
        if "=" in line and not line.startswith("#"):
            k, v = line.strip().split("=", 1)
            os.environ.setdefault(k, v)


API_KEY = os.getenv("API_KEY", "")

DB = f"{BASE}/royalsms.db"

UPLOADS = f"{BASE}/uploads"

PLANS = {1: ("Start", 50000, 2), 2: ("Standart", 70000, 4), 3: ("Pro", 100000, 5)}
os.makedirs(UPLOADS, exist_ok=True)
