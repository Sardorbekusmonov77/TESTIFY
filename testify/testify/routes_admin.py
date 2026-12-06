"""Administrator paneli. Har bir endpoint backendda admin roli bilan himoyalangan."""
import time

from flask import Blueprint, current_app, g, jsonify, request

from .db import get_db, now
from .routes_telegram import send_row
from .security import admin_required, api_error
from .telegram import TelegramError

bp = Blueprint("admin", __name__, url_prefix="/api/admin")


def audit(db, action, target=""):
    db.run("INSERT INTO admin_log(admin_id,action,target,created_at) VALUES (?,?,?,?)",
           (g.user["id"], action, str(target)[:200], now()))


@bp.get("/stats")
@admin_required
def stats():
    db = get_db()
    c = lambda sql: db.one(sql)["c"]  # noqa: E731
    return jsonify({
        "users": c("SELECT COUNT(*) c FROM users"),
        "users_active": c("SELECT COUNT(*) c FROM users WHERE is_active=1"),
        "users_telegram": c("SELECT COUNT(*) c FROM users WHERE telegram_id IS NOT NULL"),
        "tests": c("SELECT COUNT(*) c FROM tests"),
        "questions": c("SELECT COUNT(*) c FROM questions"),
        "surveys": c("SELECT COUNT(*) c FROM surveys"),
        "responses": c("SELECT COUNT(*) c FROM survey_responses WHERE status='completed'"),
        "chats": c("SELECT COUNT(*) c FROM telegram_chats"),
        "sends": c("SELECT COUNT(*) c FROM send_history"),
        "sends_failed": c("SELECT COUNT(*) c FROM send_history WHERE status IN ('failed','partial')"),
        "errors_24h": c("SELECT COUNT(*) c FROM error_log WHERE created_at >= datetime('now','-1 day')"),
    })


@bp.get("/users")
@admin_required
def users():
    db = get_db()
    q = (request.args.get("q") or "").strip()[:100]
    page = max(int(request.args.get("page", 1) or 1), 1)
    like = f"%{q}%"
    rows = db.all(
        "SELECT u.id,u.name,u.email,u.role,u.is_active,u.email_verified,u.telegram_username,"
        "(u.telegram_id IS NOT NULL) AS tg,u.created_at,"
        "(SELECT COUNT(*) FROM tests t WHERE t.user_id=u.id) AS tests,"
        "(SELECT COUNT(*) FROM surveys s WHERE s.user_id=u.id) AS surveys "
        "FROM users u WHERE (?='' OR u.name LIKE ? OR u.email LIKE ?) ORDER BY u.id DESC LIMIT 50 OFFSET ?",
        (q, like, like, (page - 1) * 50))
    total = db.one("SELECT COUNT(*) c FROM users u WHERE (?='' OR u.name LIKE ? OR u.email LIKE ?)", (q, like, like))["c"]
    return jsonify({"users": [dict(r) for r in rows], "total": total, "page": page})


@bp.patch("/users/<int:uid>")
@admin_required
def user_update(uid):
    db = get_db()
    u = db.one("SELECT * FROM users WHERE id=?", (uid,))
    if not u:
        return api_error("Foydalanuvchi topilmadi.", 404)
    d = request.get_json(silent=True) or {}
    if uid == g.user["id"] and (d.get("is_active") is False or d.get("role") == "user"):
        return api_error("O'zingizni bloklab yoki administratorlikdan chiqarib bo'lmaydi.", 400)
    if "is_active" in d:
        db.exec("UPDATE users SET is_active=?, session_version=session_version+1 WHERE id=?",
                (1 if d["is_active"] else 0, uid))
        audit(db, "blok_ochish" if d["is_active"] else "bloklash", f"user:{uid} {u['email']}")
    if d.get("role") in ("user", "admin"):
        db.exec("UPDATE users SET role=? WHERE id=?", (d["role"], uid))
        audit(db, f"rol:{d['role']}", f"user:{uid} {u['email']}")
    if d.get("unlink_telegram"):
        db.exec("UPDATE users SET telegram_id=NULL, telegram_username=NULL, telegram_name=NULL, telegram_linked_at=NULL"
                " WHERE id=?", (uid,))
        audit(db, "telegramni_uzish", f"user:{uid} {u['email']}")
    return jsonify({"ok": True})


@bp.get("/bot")
@admin_required
def bot_status():
    tg = current_app.extensions["tg"]
    out = {"configured": tg.configured, "polling": current_app.config.get("BOT_STATE")}
    if tg.configured:
        try:
            me = tg.get_me()
            out.update(ok=True, username=me.get("username"), name=me.get("first_name"))
        except TelegramError as e:
            out.update(ok=False, error=str(e))
    return jsonify(out)


@bp.get("/sends")
@admin_required
def sends():
    rows = get_db().all("SELECT h.*, u.email FROM send_history h JOIN users u ON u.id=h.user_id "
                        "ORDER BY h.id DESC LIMIT 200")
    return jsonify({"sends": [dict(send_row(r), email=r["email"]) for r in rows]})


@bp.get("/errors")
@admin_required
def errors():
    rows = get_db().all("SELECT * FROM error_log ORDER BY id DESC LIMIT 200")
    return jsonify({"errors": [dict(r) for r in rows]})


@bp.get("/log")
@admin_required
def log():
    rows = get_db().all("SELECT l.*, u.email AS admin FROM admin_log l LEFT JOIN users u ON u.id=l.admin_id "
                        "ORDER BY l.id DESC LIMIT 200")
    return jsonify({"log": [dict(r) for r in rows]})
