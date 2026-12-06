"""Telegramga yuborish: navbat, ketma-ket yuborish, xatolarni qayd etish, qayta urinish."""
import json
import threading
import time

from .db import DB, log_error, now
from .telegram import TelegramError, check_chat_access, friendly

FATAL_HINTS = ("chat not found", "not enough rights", "need administrator rights", "bot was kicked",
               "bot is not a member", "forbidden", "have no rights", "can't post")


def survey_message(app_cfg, survey, bot_username):
    """So'rovnoma xabari matni va tugmalari."""
    text = f"📊 {survey['title']}"
    if survey["description"]:
        text += f"\n\n{survey['description']}"
    buttons = []
    base = app_cfg["APP_BASE_URL"].rstrip("/")
    if survey["delivery"] in ("bot", "both") and bot_username:
        buttons.append([{"text": "🤖 Botda javob berish", "url": f"https://t.me/{bot_username}?start=sv_{survey['slug']}"}])
    if survey["delivery"] in ("link", "both"):
        buttons.append([{"text": "🌐 Saytda javob berish", "url": f"{base}/s/{survey['slug']}"}])
    return text, buttons


def create_send(db, user_id, kind, ref_id, title, chat, send_key, items):
    """send_history va send_items yozuvlarini yaratadi. items: [(question_id|None, label, payload_dict)]."""
    with db.tx():
        sid = db.run(
            "INSERT INTO send_history(user_id,send_key,kind,ref_id,title,chat_id,chat_title,status,total,created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (user_id, send_key, kind, ref_id, title, chat["chat_id"], chat["title"], "queued", len(items), now()))
        for pos, (qid, label, payload) in enumerate(items):
            db.run("INSERT INTO send_items(send_id,position,question_id,label,payload) VALUES (?,?,?,?,?)",
                   (sid, pos, qid, label[:120], json.dumps(payload, ensure_ascii=False)))
    return sid


def start_send(app, send_id):
    if app.config.get("SEND_SYNC"):
        run_send(app, send_id)
    else:
        threading.Thread(target=run_send, args=(app, send_id), daemon=True, name=f"send-{send_id}").start()


def _recount(db, send_id):
    r = db.one("SELECT SUM(status='sent') s, SUM(status='failed') f FROM send_items WHERE send_id=?", (send_id,))
    db.exec("UPDATE send_history SET sent=?, failed=? WHERE id=?", (r["s"] or 0, r["f"] or 0, send_id))


def run_send(app, send_id):
    db = DB(app.config["DB_PATH"])
    tg = app.extensions["tg"]
    delay = app.config["SEND_DELAY"]
    try:
        h = db.one("SELECT * FROM send_history WHERE id=?", (send_id,))
        if not h:
            return
        # atomik "egallash": bir vaqtda faqat bitta ishchi bir yuborishni bajaradi
        if db.exec("UPDATE send_history SET status='running', error=NULL, finished_at=NULL"
                   " WHERE id=? AND status!='running'", (send_id,)) != 1:
            return
        user = db.one("SELECT * FROM users WHERE id=?", (h["user_id"],))
        items = db.all("SELECT * FROM send_items WHERE send_id=? AND status IN ('pending','failed') ORDER BY position",
                       (send_id,))
        # yuborishdan oldin ruxsatlarni qayta tekshiramiz (bot olib tashlangan yoki huquq bekor qilingan bo'lishi mumkin)
        try:
            if not user or user["telegram_id"] is None:
                raise TelegramError("Telegram akkaunti ulanmagan.")
            check_chat_access(tg, h["chat_id"], user["telegram_id"])
        except TelegramError as e:
            msg = friendly(e) if not e.description.startswith(("Siz ", "Bot ", "Botga", "Telegram akkaunti", "Shaxsiy")) \
                else e.description
            log_error(db, f"send:{send_id}", f"Ruxsat tekshiruvi: {e}")
            db.exec("UPDATE send_items SET status='failed', error=? WHERE send_id=? AND status IN ('pending','failed')",
                    (msg, send_id))
            _recount(db, send_id)
            db.exec("UPDATE send_history SET status='failed', error=?, finished_at=? WHERE id=?", (msg, now(), send_id))
            return

        abort_msg = None
        first = True
        for it in items:
            if abort_msg:
                db.exec("UPDATE send_items SET status='failed', error=? WHERE id=?", (abort_msg, it["id"]))
                continue
            if not first and delay:
                time.sleep(delay)  # Telegram chegarasi: guruhga ~20 xabar/daqiqa, kanalga ~1/soniya
            first = False
            payload = json.loads(it["payload"])
            for attempt in range(4):
                try:
                    if "question" in payload:
                        res = tg.send_poll_quiz(h["chat_id"], payload["question"], payload["options"],
                                                payload["correct"], payload.get("explanation", ""))
                        poll_id = (res.get("poll") or {}).get("id")
                    else:
                        markup = {"inline_keyboard": payload["buttons"]} if payload.get("buttons") else None
                        res = tg.send_message(h["chat_id"], payload["text"], reply_markup=markup)
                        poll_id = None
                    db.exec("UPDATE send_items SET status='sent', error=NULL, message_id=?, poll_id=? WHERE id=?",
                            (res.get("message_id"), poll_id, it["id"]))
                    break
                except TelegramError as e:
                    if e.retry_after and attempt < 3:
                        time.sleep(min(e.retry_after, 60) + 1)
                        continue
                    msg = friendly(e)
                    log_error(db, f"send:{send_id}", f"{it['label'][:40]}: {e}")
                    db.exec("UPDATE send_items SET status='failed', error=? WHERE id=?", (msg, it["id"]))
                    if any(k in e.description.lower() for k in FATAL_HINTS):
                        abort_msg = msg  # qolganlarini bekorga urinmaymiz
                    break
            _recount(db, send_id)

        _recount(db, send_id)
        h = db.one("SELECT * FROM send_history WHERE id=?", (send_id,))
        status = "done" if h["failed"] == 0 else ("failed" if h["sent"] == 0 else "partial")
        err = abort_msg or (None if status == "done" else "Ba'zi savollar yuborilmadi.")
        db.exec("UPDATE send_history SET status=?, error=?, finished_at=? WHERE id=?", (status, err, now(), send_id))
    except Exception as e:  # noqa: BLE001
        log_error(db, f"send:{send_id}", f"Kutilmagan xato: {e!r}")
        db.exec("UPDATE send_history SET status='failed', error=?, finished_at=? WHERE id=?",
                ("Ichki xatolik yuz berdi.", now(), send_id))
    finally:
        db.close()


def recover_stuck(db):
    """Server qayta ishga tushganda 'running' holatida qolgan yuborishlarni yakunlaydi."""
    db.exec("UPDATE send_history SET status='partial', error='Server qayta ishga tushdi; yuborilmaganlarini qayta yuboring.',"
            " finished_at=? WHERE status IN ('running','queued')", (now(),))
    db.exec("UPDATE send_items SET status='failed', error='Server qayta ishga tushdi.' WHERE status='pending' AND send_id IN "
            "(SELECT id FROM send_history WHERE status='partial')")
    for r in db.all("SELECT id FROM send_history WHERE status='partial'"):
        _recount(db, r["id"])
