"""AI yordamchi: Groq (bepul tarif) orqali sayt bo'yicha savollarga javob"""
import json, os, time
import requests
from flask import request, g
from core import app
from db import plans
from ops import log

# Birinchi model limiti tugasa, keyingisi ishlatiladi
MODELS = os.getenv("GROQ_MODELS", "openai/gpt-oss-20b,openai/gpt-oss-120b").split(",")
DAILY = int(os.getenv("AI_DAILY", "10"))     # bitta foydalanuvchiga kuniga
hits = {}

PROMPT = """Sen RoyalSms saytining yordamchisisan. Foydalanuvchi qaysi tilda yozsa, shu tilda javob ber (odatda o‘zbekcha).
Javob qisqa va oddiy bo‘lsin (ko‘pi bilan 5-6 gap), markdown, jadval va yulduzcha ishlatma.
Faqat sayt haqidagi savollarga javob ber. Bilmagan narsangni o‘ylab topma, aniq narx aytma: narx xizmat sahifasida ko‘rinadi.
Buyurtma, pul yoki balansga oid muammoni o‘zing hal qila olmaysan: «Murojaat» sahifasiga yo‘naltir.
Parol, karta ma’lumoti yoki API kalitni hech qachon so‘rama.

SAYT QO‘LLANMASI:
- Virtual raqam: menyuda Xizmatlar → Virtual raqam → tarmoq → davlat → Sotib olish. Kod «Buyurtmalar» sahifasida, «Kodni olish» tugmasi bilan keladi.
- Telegram raqami bekor qilinmaydi. Boshqa tarmoq raqamini kod kelmagan bo‘lsa bekor qilish mumkin. 2 soat ichida kod kelmasa, pul balansga qaytadi.
- SMM nakrutka: Xizmatlar → SMM → tarmoq → bo‘lim → xizmat → havola va miqdor → Buyurtma berish. Holati «SMM buyurtmalarim»da. Bekor bo‘lsa pul qaytadi, qisman bajarilsa qolgan qismi qaytadi. Profil/kanal ochiq bo‘lishi kerak.
- Balans to‘ldirish: «Hisobni to‘ldirish» → ko‘rsatilgan kartaga pul o‘tkazish → summa va chek rasmini yuborish → admin tasdiqlaydi.
- Profil: ism, parol, IP cheklovi va ikkita API kalit: virtual raqam uchun /api, SMM uchun /api/v2. Qo‘llanma «API» sahifasida.
- Tariflar (30 kun, faqat raqam narxiga chegirma): {plans}"""


def reply(history):
    plan_text = "; ".join(f"{n}: {p} so‘m, -{d}%" for n, p, d in plans().values())
    messages = [{"role": "system", "content": PROMPT.replace("{plans}", plan_text)}] + history
    for model in MODELS:
        body = {"model": model.strip(), "messages": messages, "max_completion_tokens": 1000, "temperature": 0.3}
        if "gpt-oss" in model:
            body.update(reasoning_effort="low", include_reasoning=False)
        try:
            r = requests.post("https://api.groq.com/openai/v1/chat/completions", json=body, timeout=30,
                              headers={"Authorization": "Bearer " + os.getenv("GROQ_API_KEY", "")})
            text = r.json()["choices"][0]["message"]["content"]
            if text:
                return text.strip()
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
            pass
        log.warning("Groq javob bermadi: model=%s", model)
    return None


@app.route("/assistant", methods=["POST"])
def assistant():
    if not g.user:
        return {"answer": "Savol berish uchun avval hisobingizga kiring."}
    if not os.getenv("GROQ_API_KEY"):
        return {"answer": "Yordamchi hali sozlanmagan."}
    now = time.time()
    used = [t for t in hits.get(g.user["id"], []) if now - t < 86400]
    if len(used) >= DAILY:
        return {"answer": "Bugungi savollar limiti tugadi. «Murojaat» sahifasiga yozing."}
    if len([t for t in used if now - t < 60]) >= 4:
        return {"answer": "Biroz sekinroq 🙂 Bir daqiqadan keyin qayta yozing."}
    try:
        history = [{"role": m["role"], "content": str(m["content"])[:500]}
                   for m in json.loads(request.form["history"])[-5:] if m["role"] in ("user", "assistant")]
    except (ValueError, KeyError, TypeError):
        history = []
    if not history or history[-1]["role"] != "user":
        return {"answer": "Savolingizni yozing."}
    hits[g.user["id"]] = used + [now]
    return {"answer": reply(history) or "Yordamchi hozir band. Birozdan keyin urinib ko‘ring yoki «Murojaat»ga yozing."}
