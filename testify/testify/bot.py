"""Telegram bot: akkauntni ulash, guruh/kanalga qo'shilish hodisalari, so'rovnomaga bot orqali javob berish,
quiz so'rovlari natijalarini yig'ish. getUpdates (long polling) orqali ishlaydi."""
import json
import threading
import time

from .db import DB, log_error, now
from .security import consume_token, respondent_hash
from .telegram import TelegramError, check_chat_access

HELP = ("Salom! Men TESTIFY botiman.\n\n"
        "• Hisobingizni ulash uchun TESTIFY saytidagi «Telegram botni ulash» tugmasidan foydalaning.\n"
        "• So'rovnomada qatnashish uchun guruh/kanaldagi «Botda javob berish» tugmasini bosing.")


# ----------------------------- menyu tugmalari (YANGI) ----------------------
def menu_markup(app):
    base = app.config["APP_BASE_URL"].rstrip("/")
    rows = []
    if base.startswith("https"):  # Telegram localhost havolasini qabul qilmaydi
        rows.append([{"text": "🌐 Saytni ochish", "url": base}])
    rows.append([{"text": "🔗 Akkauntni ulash", "callback_data": "menu:link"},
                 {"text": "❓ Yordam", "callback_data": "menu:help"}])
    return {"inline_keyboard": rows}


def handle_menu_callback(app, tg, cb):
    chat_id = ((cb.get("message") or {}).get("chat") or {}).get("id")
    tg.answer_callback(cb["id"])
    if not chat_id:
        return
    if cb.get("data") == "menu:help":
        tg.send_message(chat_id, HELP)
    elif cb.get("data") == "menu:link":
        tg.send_message(chat_id, "Akkauntni ulash uchun saytga kiring va «Telegram botni ulash» "
                                 "tugmasini bosing:\n" + app.config["APP_BASE_URL"])


def _name(u):
    return " ".join(x for x in (u.get("first_name"), u.get("last_name")) if x) or u.get("username") or "Foydalanuvchi"


# ----------------------------- yordamchilar ---------------------------------
def _survey_questions(db, sid):
    qs = db.all("SELECT * FROM survey_questions WHERE survey_id=? ORDER BY position", (sid,))
    return qs


def _send_question(db, tg, chat_id, response, survey, upto_answered):
    qs = _survey_questions(db, survey["id"])
    answered = {r["question_id"] for r in db.all("SELECT question_id FROM survey_answers WHERE response_id=?",
                                                 (response["id"],))}
    nxt = next((q for q in qs if q["id"] not in answered), None)
    if nxt is None:
        db.exec("UPDATE survey_responses SET status='completed', completed_at=? WHERE id=?", (now(), response["id"]))
        tg.send_message(chat_id, "✅ Rahmat! Javoblaringiz qabul qilindi.")
        return
    idx = qs.index(nxt) + 1
    opts = db.all("SELECT id,text FROM survey_options WHERE question_id=? ORDER BY position", (nxt["id"],))
    kb = [[{"text": o["text"][:60], "callback_data": f"a:{response['id']}:{nxt['id']}:{o['id']}"}] for o in opts]
    tg.send_message(chat_id, f"Savol {idx}/{len(qs)}\n\n{nxt['text']}", reply_markup={"inline_keyboard": kb})


def start_survey(app, db, tg, chat_id, from_user, slug):
    s = db.one("SELECT * FROM surveys WHERE slug=?", (slug,))
    if not s:
        return tg.send_message(chat_id, "Bunday so'rovnoma topilmadi.")
    if s["status"] != "open":
        return tg.send_message(chat_id, "Bu so'rovnoma yopilgan.")
    if s["delivery"] == "link":
        return tg.send_message(chat_id, "Bu so'rovnomaga faqat sayt havolasi orqali javob beriladi.")
    key = respondent_hash(app.config["SECRET_KEY"], s["id"], "tg", from_user["id"])
    if not s["allow_multiple"] and db.one(
            "SELECT 1 FROM survey_responses WHERE survey_id=? AND respondent_key=? AND status='completed'",
            (s["id"], key)):
        return tg.send_message(chat_id, "Siz bu so'rovnomaga allaqachon javob bergansiz. Rahmat!")
    # tugallanmagan eski urinishni tashlab, yangidan boshlaymiz
    db.exec("DELETE FROM survey_responses WHERE survey_id=? AND respondent_key=? AND status='in_progress'", (s["id"], key))
    anon = bool(s["anonymous"])
    rid = db.run("INSERT INTO survey_responses(survey_id,respondent_key,telegram_id,respondent_name,source,status,created_at)"
                 " VALUES (?,?,?,?,?,?,?)",
                 (s["id"], key, None if anon else from_user["id"], None if anon else _name(from_user), "bot",
                  "in_progress", now()))
    head = f"📊 {s['title']}" + (f"\n\n{s['description']}" if s["description"] else "")
    head += "\n\n" + ("Javoblaringiz anonim saqlanadi." if anon else "Javoblaringiz ismingiz bilan saqlanadi.")
    tg.send_message(chat_id, head)
    resp = db.one("SELECT * FROM survey_responses WHERE id=?", (rid,))
    _send_question(db, tg, chat_id, resp, s, 0)


def handle_callback(app, db, tg, cb):
    data = cb.get("data") or ""
    if data.startswith("menu:"):  # YANGI: menyu tugmalari
        return handle_menu_callback(app, tg, cb)
    uid = cb["from"]["id"]
    msg = cb.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    try:
        _, rid, qid, oid = data.split(":")
        rid, qid, oid = int(rid), int(qid), int(oid)
    except ValueError:
        return tg.answer_callback(cb["id"])
    r = db.one("SELECT * FROM survey_responses WHERE id=?", (rid,))
    ok = False
    if r and r["status"] == "in_progress" and chat_id == uid:
        s = db.one("SELECT * FROM surveys WHERE id=?", (r["survey_id"],))
        # javob egasini tekshiramiz: kalit shu foydalanuvchining Telegram ID'sidan hosil bo'lgan bo'lishi shart
        if s["status"] == "open" and r["respondent_key"] == respondent_hash(
                app.config["SECRET_KEY"], s["id"], "tg", uid):
            opt = db.one("SELECT o.text FROM survey_options o JOIN survey_questions q ON q.id=o.question_id "
                         "WHERE o.id=? AND q.id=? AND q.survey_id=?", (oid, qid, s["id"]))
            q = db.one("SELECT text FROM survey_questions WHERE id=?", (qid,))
            if opt:
                db.exec("INSERT OR REPLACE INTO survey_answers(response_id,question_id,option_id) VALUES (?,?,?)",
                        (rid, qid, oid))
                ok = True
                try:
                    tg.edit_message_text(chat_id, msg["message_id"], f"{q['text']}\n\n✔ Javobingiz: {opt['text']}")
                except TelegramError:
                    pass
                tg.answer_callback(cb["id"])
                _send_question(db, tg, chat_id, r, s, 0)
    if not ok:
        tg.answer_callback(cb["id"], "Bu so'rovnoma yopilgan yoki javob qabul qilinmadi.")


def handle_message(app, db, tg, m):
    chat = m.get("chat") or {}
    text = (m.get("text") or "").strip()
    frm = m.get("from") or {}
    if chat.get("type") != "private" or not frm or frm.get("is_bot"):
        return
    if not text.startswith("/start"):
        return tg.send_message(chat["id"], HELP, reply_markup=menu_markup(app))  # YANGI: tugmalar bilan
    payload = text[6:].strip()
    if payload.startswith("link_"):
        return link_account(db, tg, chat["id"], frm, payload[5:])
    if payload.startswith("sv_"):
        return start_survey(app, db, tg, chat["id"], frm, payload[3:])
    return tg.send_message(chat["id"], HELP, reply_markup=menu_markup(app))  # YANGI: tugmalar bilan


def link_account(db, tg, chat_id, frm, token):
    with db.tx():
        uid = consume_token(db, token, "tglink")
        if not uid:
            return tg.send_message(chat_id, "❌ Ulanish havolasi yaroqsiz yoki muddati tugagan. "
                                            "Saytda yangi havola oling.")
        other = db.one("SELECT id FROM users WHERE telegram_id=? AND id!=?", (frm["id"], uid))
        if other:
            return tg.send_message(chat_id, "❌ Bu Telegram akkaunti boshqa TESTIFY hisobiga ulangan. "
                                            "Avval o'sha hisobdan uzing.")
        db.exec("UPDATE users SET telegram_id=?, telegram_username=?, telegram_name=?, telegram_linked_at=? WHERE id=?",
                (frm["id"], frm.get("username"), _name(frm), now(), uid))
    tg.send_message(chat_id, "✅ Telegram akkauntingiz TESTIFY hisobiga ulandi!\n\n"
                             "Endi meni o'z guruh yoki kanalingizga qo'shing (kanalda post yuborish huquqi bilan "
                             "administrator qiling) va saytdan test yuboring.")


def handle_my_chat_member(app, db, tg, ev):
    chat = ev.get("chat") or {}
    if chat.get("type") not in ("group", "supergroup", "channel"):
        return
    new = ev.get("new_chat_member") or {}
    st = new.get("status")
    if chat["type"] == "channel":
        can_post = st == "creator" or (st == "administrator" and new.get("can_post_messages", False))
    else:
        can_post = st in ("member", "administrator", "creator") or (st == "restricted" and new.get("can_send_polls"))
    frm = ev.get("from") or {}
    db.exec("INSERT INTO known_chats(chat_id,title,username,chat_type,bot_status,can_post,added_by_tg_id,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title,"
            " username=excluded.username, bot_status=excluded.bot_status, can_post=excluded.can_post,"
            " added_by_tg_id=excluded.added_by_tg_id, updated_at=excluded.updated_at",
            (chat["id"], chat.get("title"), chat.get("username"), chat["type"], st, int(bool(can_post)), frm.get("id"),
             now()))
    # huquq bekor qilingan yoki bot olib tashlangan: saqlangan manzillarda belgilab qo'yamiz
    db.exec("UPDATE telegram_chats SET can_post=? WHERE chat_id=?", (int(bool(can_post)), chat["id"]))
    if can_post and frm.get("id"):
        u = db.one("SELECT * FROM users WHERE telegram_id=?", (frm["id"],))
        if u:  # qo'shgan odam ulangan foydalanuvchi va shu manzil administratori bo'lsa, ro'yxatga avtomatik qo'shamiz
            try:
                info = check_chat_access(tg, chat["id"], frm["id"])
            except TelegramError:
                return
            db.exec("INSERT INTO telegram_chats(user_id,chat_id,title,username,chat_type,can_post,created_at)"
                    " VALUES (?,?,?,?,?,1,?) ON CONFLICT(user_id,chat_id) DO UPDATE SET can_post=1,"
                    " title=excluded.title, username=excluded.username",
                    (u["id"], info["chat_id"], info["title"], info["username"], info["chat_type"], now()))


def handle_poll(db, poll):
    row = db.one("SELECT id FROM send_items WHERE poll_id=?", (poll.get("id"),))
    if row:
        db.exec("UPDATE send_items SET option_counts=?, voter_total=? WHERE id=?",
                (json.dumps([o.get("voter_count", 0) for o in poll.get("options", [])]),
                 poll.get("total_voter_count", 0), row["id"]))


def process_update(app, db, upd):
    tg = app.extensions["tg"]
    if "message" in upd:
        handle_message(app, db, tg, upd["message"])
    elif "callback_query" in upd:
        handle_callback(app, db, tg, upd["callback_query"])
    elif "my_chat_member" in upd:
        handle_my_chat_member(app, db, tg, upd["my_chat_member"])
    elif "poll" in upd:
        handle_poll(db, upd["poll"])


# ----------------------------- polling oqimi --------------------------------
class BotRunner(threading.Thread):
    def __init__(self, app):
        super().__init__(daemon=True, name="bot-poller")
        self.app = app
        self.stop_flag = threading.Event()
        app.config["BOT_STATE"] = {"running": True, "last_ok": None, "last_error": None, "updates": 0}

    def run(self):
        app = self.app
        tg = app.extensions["tg"]
        db = DB(app.config["DB_PATH"])
        state = app.config["BOT_STATE"]
        try:
            tg.call("deleteWebhook")
        except TelegramError as e:
            state["last_error"] = str(e)
        offset, backoff = 0, 1
        while not self.stop_flag.is_set():
            try:
                updates = tg.get_updates(offset, timeout=25)
                state["last_ok"], state["last_error"], backoff = now(), None, 1
                for u in updates:
                    offset = u["update_id"] + 1
                    state["updates"] += 1
                    try:
                        process_update(app, db, u)
                    except TelegramError as e:
                        log_error(db, "bot", f"update {u.get('update_id')}: {e}")
                    except Exception as e:  # noqa: BLE001 - bitta yangilanish botni to'xtatmasin
                        log_error(db, "bot", f"update {u.get('update_id')}: {e!r}")
            except TelegramError as e:
                state["last_error"] = str(e)
                if backoff == 1:
                    log_error(db, "bot", f"polling: {e}")
                time.sleep(backoff)
                backoff = min(backoff * 2, 60)
        db.close()


def start_bot(app):
    if not app.extensions["tg"].configured:
        app.logger.warning("BOT_TOKEN yo'q: bot ishga tushirilmadi.")
        return None
    r = BotRunner(app)
    r.start()
    app.extensions["bot_runner"] = r
    return r