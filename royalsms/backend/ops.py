"""Log fayl va bazaning kunlik zaxira nusxasi"""
import glob, logging, os, sqlite3, time
from logging.handlers import RotatingFileHandler
from config import BASE, DB

log = logging.getLogger("royalsms")
log.setLevel(logging.INFO)
_format = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
for _handler in (RotatingFileHandler(f"{BASE}/royalsms.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"),
                 logging.StreamHandler()):
    _handler.setFormatter(_format)
    log.addHandler(_handler)


def backup(keep=7):
    """Bugungi nusxa bo'lmasa yaratadi, eng oxirgi `keep` tasini saqlaydi."""
    folder = f"{BASE}/backups"
    os.makedirs(folder, exist_ok=True)
    target = f"{folder}/royalsms-{time.strftime('%Y-%m-%d')}.db"
    if os.path.exists(target):
        return target
    source, copy = sqlite3.connect(DB), sqlite3.connect(target + ".tmp")
    try:
        source.backup(copy)
    finally:
        source.close()
        copy.close()
    os.replace(target + ".tmp", target)
    for old in sorted(glob.glob(f"{folder}/royalsms-*.db"))[:-keep]:
        os.remove(old)
    log.info("Zaxira nusxa: %s", target)
    return target
