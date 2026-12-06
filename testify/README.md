# TESTIFY

Telegram guruh/kanallari uchun testlar (Quiz Poll) va so'rovnomalar platformasi. Interfeys — o'zbekcha.

## Ishga tushirish
```bash
pip install -r requirements.txt
cp .env.example .env   # qiymatlarni to'ldiring, so'ng: export $(grep -v '^#' .env | xargs)
python run.py          # http://localhost:5000
```
1. @BotFather orqali bot yarating, tokenni `BOT_TOKEN` ga yozing.
2. `ADMIN_EMAIL` bilan ro'yxatdan o'ting — shu hisob administrator bo'ladi (yoki `flask --app testify make-admin`).
3. Email yuborish uchun `SMTP_*` ni sozlang. SMTP yo'q va `TESTIFY_DEV=1` bo'lsa, tasdiqlash havolasi sahifada ko'rsatiladi.
4. Ishlab chiqarish: `gunicorn run:app --workers 1 --threads 8` (Procfile bor; bot polling bitta jarayonda ishlashi shart).

## Foydalanish
Kabinet → «Telegram botni ulash» → botni guruhga qo'shing (kanalda post huquqi bilan administrator) → @username kiriting → test yarating → Yuborish.

## Testlar
`python -m pytest tests -q` (25 ta test: parser, auth, ruxsatlar, yuborish, so'rovnoma, bot, admin).

## Muhim eslatmalar
- Texnologiya: Flask + SQLite (Django/PostgreSQL emas). Sxema `testify/db.py` da; PostgreSQL'ga o'tish uchun SQL qatlamini moslash kerak. Admin rollari `users.role` da.
- Quiz natijalari botga Telegram yuborgan `poll` yangilanishlaridan olinadi.
- Zaxira nusxa: `data/testify.db` faylini muntazam nusxalang (`sqlite3 data/testify.db ".backup backup.db"`).
- Keyingi versiyaga qoldirilgan: DOCX/PDF/XLSX import, Google kirish, eksport.

## Telefonda ishlatish
Sayt telefon uchun moslashgan va o'rnatiladigan ilova (PWA) sifatida ishlaydi. Buning uchun dastur internetda (HTTPS) joylashgan bo'lishi kerak, masalan Railway:
1. Loyihani GitHub'ga yuklang → railway.app → New Project → Deploy from GitHub.
2. Variables bo'limiga `.env.example` dagi qiymatlarni kiriting (`APP_BASE_URL` = Railway bergan https manzil).
3. Volume qo'shib, `TESTIFY_DB=/data/testify.db` qiling (bazani saqlash uchun).
4. Telefonda saytni oching: Chrome → ⋮ → «Bosh ekranga qo'shish»; iPhone Safari → Ulashish → «Bosh ekranga qo'shish».
