RoyalSMS

PAPKALAR
  backend/    Python kodi (app.py - ishga tushirish), tests/ - testlar
  backend/data/   .env, royalsms.db, uploads/, backups/, royalsms.log
  frontend/   templates/ (HTML), static/ (CSS)

ISHGA TUSHIRISH
  1. backend/data/env_namuna.txt ni ".env" deb nomlang va API_KEY ni yozing.
  2. Windows: start.bat ni ikki marta bosing.
     Boshqa tizim: pip install -r requirements.txt && python backend/app.py
  3. http://127.0.0.1:5000

ESKI VERSIYADAN KO'CHIRISH
  .env, royalsms.db, uploads/ va backups/ ni backend/data/ ichiga qo'ying.

TEST
  python backend/tests/test_app.py
  python backend/tests/test_security.py

SMM NAKRUTKA
  backend/data/.env ga yozing:
    SMM_API_URL=https://locksmm.com/api/v2
    SMM_API_KEY=kalitingiz
  Xizmatlar o'zi yuklanadi (har 10 daqiqada yangilanadi). Ustama: Admin > Sozlamalar.
  Panel valyutasi so'm bo'lmasa: SMM_RATE=1 birlik necha so'm.
