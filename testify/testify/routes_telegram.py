"""Telegram akkauntini ulash, guruh/kanallar, yuborish va yuborishlar tarixi."""
import json
import re
import sqlite3

from flask import Blueprint, current_app, g, jsonify, request

from .db import get_db, log_error, now
from .routes_content import load_survey, load_test
from .security import api_error, clean_str, issue_token, login_required, rate_limit
from .sender import create_send, start_send, survey_message
from .telegram import TelegramError, check_chat_access, friendly

bp = Blueprint("telegram", __name__, url_prefix="/api")

LINK_TTL = 10 * 60


def _tg():
    return current_app.extensions["tg"]


def bot_username():
    cfg = current_app.config
    if cfg.get("BOT_USERNAME"):
        return cfg["BOT_USERNAME"]
    try:  # bir marta so'raymiz va eslab qolamiz
        cfg["BOT_USERNAME"] = _tg().get_me().get("username", "")
    except TelegramError:
        return ""
    return cfg["BOT_USERNAME"]


def _fresh_user():
    return get_db().one("SELECT * FROM users WHERE id=?", (g.user["id"],))


# ---------------------------- akkauntni ulash --------------------------------
@bp.get("/telegram/status")
@login_required
def tg_status():
    u = _fresh_user()
    return jsonify({"linked": u["telegram_id"] is not None, "username": u["telegram_username"],
                    "name": u["telegram_name"], "linked_at": u["telegram_linked_at"],
                    "bot_configured": _tg().configured, "bot_username": bot_username() or None})


@bp.post("/telegram/link")
@login_required
def tg_link():
    if not _tg().configured:
        return api_error("Telegram bot serverda sozlanmagan. Administratorga murojaat qiling.", 503)
    u = _fresh_user()
    if u["telegram_id"] is not None:
        return api_error("Telegram allaqachon ulangan.", 409)
    if not rate_limit("tglink", 10, 600):
        return api_error("Juda ko'p urinish.", 429)
    uname = bot_username()
    if not uname:
        return api_error("Bot ma'lumotlarini olib bo'lmadi. Keyinroq urinib ko'ring.", 503)
    tok = issue_token(get_db(), u["id"], "tglink", LINK_TTL)
    return jsonify({"url": f"https://t.me/{uname}?start=link_{tok}", "expires_in": LINK_TTL})


@bp.delete("/telegram/link")
@login_required
def tg_unlink():
    """Akkauntni uzadi. Botni guruh/kanaldan olib tashlamaydi (alohida amal)."""
    db = get_db()
    with db.tx():
        db.exec("UPDATE users SET telegram_id=NULL, telegram_username=NULL, telegram_name=NULL,"
                " telegram_linked_at=NULL WHERE id=?", (g.user["id"],))
        db.exec("UPDATE tokens SET used_at=? WHERE user_id=? AND kind='tglink' AND used_at IS NULL", (now(), g.user["id"]))
    return jsonify({"ok": True})


# ---------------------------- guruh va kanallar ------------------------------
def chat_row(r):
    return {"id": r["id"], "chat_id": r["chat_id"], "title": r["title"], "username": r["username"],
            "type": r["chat_type"], "can_post": bool(r["can_post"]), "created_at": r["created_at"]}


@bp.get("/chats")
@login_required
def chats_list():
    rows = get_db().all("SELECT * FROM telegram_chats WHERE user_id=? ORDER BY title COLLATE NOCASE", (g.user["id"],))
    return jsonify({"chats": [chat_row(r) for r in rows]})


@bp.post("/chats")
@login_required
def chats_add():
    """Guruh/kanalni @username yoki ID bo'yicha ulaydi. Bot va foydalanuvchi huquqlari tekshiriladi."""
    u = _fresh_user()
    if u["telegram_id"] is None:
        return api_error("Avval Telegram akkauntingizni ulang.", 409)
    ref = clean_str((request.get_json(silent=True) or {}).get("chat"), 100)
    if re.match(r"^https?://t\.me/", ref):
        ref = "@" + ref.rstrip("/").split("/")[-1]
    if re.fullmatch(r"-?\d+", ref):
        ref = int(ref)
    elif re.fullmatch(r"[A-Za-z0-9_]{4,64}", ref or ""):
        ref = "@" + ref
    elif not re.fullmatch(r"@[A-Za-z0-9_]{4,64}", str(ref)):
        return api_error("Manzilni @username, t.me havolasi yoki chat ID ko'rinishida kiriting.")
    if not rate_limit("chatadd", 30, 600):
        return api_error("Juda ko'p urinish.", 429)
    try:
        info = check_chat_access(_tg(), ref, u["telegram_id"])
    except TelegramError as e:
        return api_error(_msg(e), 400)
    db = get_db()
    existing = db.one("SELECT id FROM telegram_chats WHERE user_id=? AND chat_id=?", (u["id"], info["chat_id"]))
    if existing:
        db.exec("UPDATE telegram_chats SET title=?, username=?, can_post=1 WHERE id=?",
                (info["title"], info["username"], existing["id"]))
        rid = existing["id"]
    else:
        rid = db.run("INSERT INTO telegram_chats(user_id,chat_id,title,username,chat_type,can_post,created_at)"
                     " VALUES (?,?,?,?,?,1,?)", (u["id"], info["chat_id"], info["title"], info["username"],
                                                 info["chat_type"], now()))
    return jsonify({"chat": chat_row(db.one("SELECT * FROM telegram_chats WHERE id=?", (rid,)))}), 201


def _msg(e):
    d = e.description
    own = ("Siz ", "Bot ", "Botga", "Telegram akkaunti", "Shaxsiy")
    return d if d.startswith(own) else friendly(e)


@bp.post("/chats/<int:cid>/check")
@login_required
def chats_check(cid):
    db = get_db()
    r = db.one("SELECT * FROM telegram_chats WHERE id=? AND user_id=?", (cid, g.user["id"]))
    if not r:
        return api_error("Manzil topilmadi.", 404)
    u = _fresh_user()
    if u["telegram_id"] is None:
        return api_error("Avval Telegram akkauntingizni ulang.", 409)
    try:
        info = check_chat_access(_tg(), r["chat_id"], u["telegram_id"])
        db.exec("UPDATE telegram_chats SET can_post=1, title=?, username=? WHERE id=?",
                (info["title"], info["username"], cid))
        return jsonify({"ok": True, "chat": chat_row(db.one("SELECT * FROM telegram_chats WHERE id=?", (cid,)))})
    except TelegramError as e:
        db.exec("UPDATE telegram_chats SET can_post=0 WHERE id=?", (cid,))
        return api_error(_msg(e), 400, can_post=False)


@bp.delete("/chats/<int:cid>")
@login_required
def chats_delete(cid):
    n = get_db().exec("DELETE FROM telegram_chats WHERE id=? AND user_id=?", (cid, g.user["id"]))
    return jsonify({"ok": True}) if n else api_error("Manzil topilmadi.", 404)


# ---------------------------- yuborish ---------------------------------------
def send_row(r):
    return {"id": r["id"], "kind": r["kind"], "ref_id": r["ref_id"], "title": r["title"],
            "chat_title": r["chat_title"], "status": r["status"], "total": r["total"], "sent": r["sent"],
            "failed": r["failed"], "error": r["error"], "created_at": r["created_at"],
            "finished_at": r["finished_at"]}


@bp.post("/send")
@login_required
def send():
    d = request.get_json(silent=True) or {}
    kind = d.get("kind")
    key = clean_str(d.get("send_key"), 80)
    if kind not in ("test", "survey") or not key:
        return api_error("So'rov noto'g'ri.")
    db = get_db()
    # takroriy so'rov: xuddi shu kalit bilan avval yaratilgan yuborishni qaytaramiz (qayta yubormaymiz)
    dup = db.one("SELECT * FROM send_history WHERE user_id=? AND send_key=?", (g.user["id"], key))
    if dup:
        return jsonify({"send": send_row(dup), "duplicate": True})
    u = _fresh_user()
    if u["telegram_id"] is None:
        return api_error("Avval Telegram akkauntingizni ulang.", 409)
    chat = db.one("SELECT * FROM telegram_chats WHERE id=? AND user_id=?", (d.get("chat_id"), g.user["id"]))
    if not chat:
        return api_error("Manzil topilmadi. Avval kabinetda guruh/kanalni ulang.", 404)

    if kind == "test":
        t = load_test(db, d.get("ref_id") or 0, g.user["id"])
        if not t:
            return api_error("Test topilmadi.", 404)
        if not t["valid"]:
            bad = [{"position": i + 1, "issues": [x["msg"] for x in q["issues"] if x["level"] == "error"]}
                   for i, q in enumerate(t["questions"]) if any(x["level"] == "error" for x in q["issues"])]
            return api_error("Testda tuzatilishi kerak bo'lgan savollar bor.", 422, problems=bad)
        title = t["title"]
        items = []
        for q in t["questions"]:
            ci = next(i for i, o in enumerate(q["options"]) if o["correct"])
            items.append((q["id"], q["text"], {"question": q["text"], "options": [o["text"] for o in q["options"]],
                                               "correct": ci, "explanation": q["explanation"]}))
    else:
        s = load_survey(db, d.get("ref_id") or 0, g.user["id"])
        if not s:
            return api_error("So'rovnoma topilmadi.", 404)
        if s["status"] != "open":
            return api_error("So'rovnoma yopilgan. Avval uni qayta oching.", 409)
        uname = bot_username()
        if s["delivery"] == "bot" and not uname:
            return api_error("Bot sozlanmagan, shu sabab «Bot orqali» tarqatib bo'lmaydi.", 503)
        text, buttons = survey_message(current_app.config, s, uname)
        title = s["title"]
        items = [(None, s["title"], {"text": text, "buttons": buttons})]

    # bir vaqtda ayni kontentni ayni manzilga ikki marta yuborishni oldini olamiz
    if db.one("SELECT id FROM send_history WHERE user_id=? AND kind=? AND ref_id=? AND chat_id=? "
              "AND status IN ('queued','running')", (g.user["id"], kind, t["id"] if kind == "test" else s["id"],
                                                    chat["chat_id"])):
        return api_error("Bu kontent shu manzilga hozir yuborilmoqda. Tugashini kuting.", 409)
    try:
        sid = create_send(db, g.user["id"], kind, t["id"] if kind == "test" else s["id"], title,
                          {"chat_id": chat["chat_id"], "title": chat["title"]}, key, items)
    except sqlite3.IntegrityError:
        dup = db.one("SELECT * FROM send_history WHERE user_id=? AND send_key=?", (g.user["id"], key))
        return jsonify({"send": send_row(dup), "duplicate": True})
    start_send(current_app._get_current_object(), sid)
    return jsonify({"send": send_row(db.one("SELECT * FROM send_history WHERE id=?", (sid,)))}), 202


@bp.get("/sends")
@login_required
def sends_list():
    rows = get_db().all("SELECT * FROM send_history WHERE user_id=? ORDER BY id DESC LIMIT 200", (g.user["id"],))
    return jsonify({"sends": [send_row(r) for r in rows]})


@bp.get("/sends/<int:sid>")
@login_required
def sends_get(sid):
    db = get_db()
    r = db.one("SELECT * FROM send_history WHERE id=? AND user_id=?", (sid, g.user["id"]))
    if not r:
        return api_error("Yuborish topilmadi.", 404)
    items = db.all("SELECT position,label,status,error FROM send_items WHERE send_id=? ORDER BY position", (sid,))
    return jsonify({"send": send_row(r), "items": [dict(i) for i in items]})


@bp.post("/sends/<int:sid>/retry")
@login_required
def sends_retry(sid):
    """Faqat yuborilmagan savollarni qayta yuboradi (yuborilganlari takrorlanmaydi)."""
    db = get_db()
    r = db.one("SELECT * FROM send_history WHERE id=? AND user_id=?", (sid, g.user["id"]))
    if not r:
        return api_error("Yuborish topilmadi.", 404)
    if r["status"] in ("queued", "running"):
        return api_error("Yuborish hali davom etmoqda.", 409)
    if r["failed"] == 0 and db.one("SELECT 1 FROM send_items WHERE send_id=? AND status='pending'", (sid,)) is None:
        return api_error("Qayta yuboriladigan savol yo'q.", 400)
    db.exec("UPDATE send_history SET status='queued' WHERE id=?", (sid,))
    start_send(current_app._get_current_object(), sid)
    return jsonify({"send": send_row(db.one("SELECT * FROM send_history WHERE id=?", (sid,)))}), 202
