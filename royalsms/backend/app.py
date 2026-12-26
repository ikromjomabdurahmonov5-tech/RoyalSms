"""RoyalSMS: ishga tushirish fayli"""
import os, threading
from core import app
from services import worker
from ops import log
import views_auth, views_user, views_admin, views_api, views_smm, views_smm_api, views_ai  # sahifalarni ulaydi

if __name__ == "__main__":
    from waitress import serve
    threading.Thread(target=worker, daemon=True).start()
    if os.getenv("ADMIN_PASS", "ikromjon2010") == "ikromjon2010":
        log.warning("Admin paroli oddiy. Admin panelga kirib Profil orqali almashtiring.")
    log.info("RoyalSMS: http://127.0.0.1:%s", os.getenv("PORT", "5000"))
    serve(app, host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
