"""Ro'yxatdan o'tish, kirish, email tasdiqlash, parolni tiklash."""
from flask import Blueprint, current_app, jsonify, request, session

from .db import get_db, now
from .mailer import send_mail
from .security import (EMAIL_RE, api_error, clean_str, consume_token, csrf_token, hash_password, issue_token,
                       load_user, login_required, password_problem, rate_limit, verify_password)

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

VERIFY_TTL = 60 * 60 * 24
RESET_TTL = 60 * 60


def public_user(u):
    if not u:
        return None
    return {"id": u["id"], "name": u["name"], "email": u["email"], "role": u["role"],
            "email_verified": bool(u["email_verified"]), "telegram_linked": u["telegram_id"] is not None,
            "created_at": u["created_at"]}


def _link(path, token):
    return f"{current_app.config['APP_BASE_URL'].rstrip('/')}/#/{path}?token={token}"


def _send_verify(db, user):
    tok = issue_token(db, user["id"], "verify", VERIFY_TTL)
    link = _link("verify", tok)
    send_mail(user["email"], "TESTIFY: emailni tasdiqlang",
              f"Assalomu alaykum, {user['name']}!\n\nEmailni tasdiqlash uchun havolaga o'ting:\n{link}\n\n"
              "Havola 24 soat amal qiladi. Agar siz ro'yxatdan o'tmagan bo'lsangiz, bu xatni e'tiborsiz qoldiring.")
    return link


def _dev(resp, link):
    if current_app.config.get("DEV_MODE") and not current_app.config.get("SMTP_HOST"):
        resp["dev_link"] = link
    return resp


@bp.get("/me")
def me():
    u = load_user()
    return jsonify({"user": public_user(u), "csrf": csrf_token(),
                    "bot_username": current_app.config.get("BOT_USERNAME") or None})


@bp.post("/register")
def register():
    if not rate_limit("register", 10, 3600):
        return api_error("Juda ko'p urinish. Keyinroq qayta urinib ko'ring.", 429)
    d = request.get_json(silent=True) or {}
    name, email, pw = clean_str(d.get("name"), 80), clean_str(d.get("email"), 254).lower(), d.get("password")
    if len(name) < 2:
        return api_error("Ismingizni kiriting.")
    if not EMAIL_RE.match(email):
        return api_error("Email manzili noto'g'ri.")
    prob = password_problem(pw)
    if prob:
        return api_error(prob)
    db = get_db()
    generic = {"ok": True, "message": "Emailingizga tasdiqlash havolasi yuborildi. Xatni tekshiring."}
    if db.one("SELECT id FROM users WHERE email=?", (email,)):
        return jsonify(generic)  # mavjud emailni oshkor qilmaymiz
    admin_email = (current_app.config.get("ADMIN_EMAIL") or "").lower()
    role = "admin" if admin_email and email == admin_email else "user"
    uid = db.run("INSERT INTO users(name,email,password_hash,role,email_verified,created_at) VALUES (?,?,?,?,?,?)",
                 (name, email, hash_password(pw), role,
                  0 if current_app.config["EMAIL_VERIFICATION_REQUIRED"] else 1, now()))
    user = db.one("SELECT * FROM users WHERE id=?", (uid,))
    link = _send_verify(db, user) if current_app.config["EMAIL_VERIFICATION_REQUIRED"] else None
    return jsonify(_dev(generic, link))


@bp.post("/verify")
def verify():
    d = request.get_json(silent=True) or {}
    db = get_db()
    with db.tx():
        uid = consume_token(db, d.get("token"), "verify")
        if not uid:
            return api_error("Havola yaroqsiz yoki muddati tugagan.", 400)
        db.exec("UPDATE users SET email_verified=1 WHERE id=?", (uid,))
    return jsonify({"ok": True, "message": "Email tasdiqlandi. Endi tizimga kirishingiz mumkin."})


@bp.post("/resend")
def resend():
    if not rate_limit("resend", 5, 3600):
        return api_error("Juda ko'p urinish.", 429)
    d = request.get_json(silent=True) or {}
    db = get_db()
    u = db.one("SELECT * FROM users WHERE email=?", (clean_str(d.get("email"), 254).lower(),))
    link = None
    if u and not u["email_verified"] and u["is_active"]:
        link = _send_verify(db, u)
    return jsonify(_dev({"ok": True, "message": "Agar hisob mavjud bo'lsa, havola qayta yuborildi."}, link))


@bp.post("/login")
def login():
    d = request.get_json(silent=True) or {}
    email = clean_str(d.get("email"), 254).lower()
    if not rate_limit("login", 20, 600) or not rate_limit("login:" + email, 6, 600):
        return api_error("Juda ko'p urinish. 10 daqiqadan so'ng qayta urinib ko'ring.", 429)
    db = get_db()
    u = db.one("SELECT * FROM users WHERE email=?", (email,))
    if not u or not verify_password(u["password_hash"], str(d.get("password") or "")):
        return api_error("Email yoki parol noto'g'ri.", 401)
    if not u["is_active"]:
        return api_error("Hisob bloklangan. Administrator bilan bog'laning.", 403)
    if not u["email_verified"]:
        return api_error("Avval emailingizni tasdiqlang.", 403, code="email_unverified")
    session.clear()  # session fixation'dan himoya
    session.permanent = True
    session["uid"] = u["id"]
    session["sv"] = u["session_version"]
    return jsonify({"user": public_user(u), "csrf": csrf_token()})


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


@bp.post("/forgot")
def forgot():
    if not rate_limit("forgot", 5, 3600):
        return api_error("Juda ko'p urinish.", 429)
    d = request.get_json(silent=True) or {}
    db = get_db()
    u = db.one("SELECT * FROM users WHERE email=?", (clean_str(d.get("email"), 254).lower(),))
    link = None
    if u and u["is_active"]:
        tok = issue_token(db, u["id"], "reset", RESET_TTL)
        link = _link("reset", tok)
        send_mail(u["email"], "TESTIFY: parolni tiklash",
                  f"Parolni tiklash uchun havola (1 soat amal qiladi):\n{link}\n\n"
                  "Agar siz so'ramagan bo'lsangiz, bu xatni e'tiborsiz qoldiring.")
    return jsonify(_dev({"ok": True, "message": "Agar bunday hisob mavjud bo'lsa, tiklash havolasi yuborildi."}, link))


@bp.post("/reset")
def reset():
    d = request.get_json(silent=True) or {}
    prob = password_problem(d.get("password"))
    if prob:
        return api_error(prob)
    db = get_db()
    with db.tx():
        uid = consume_token(db, d.get("token"), "reset")
        if not uid:
            return api_error("Havola yaroqsiz yoki muddati tugagan.", 400)
        db.exec("UPDATE users SET password_hash=?, session_version=session_version+1, email_verified=1 WHERE id=?",
                (hash_password(d["password"]), uid))
    return jsonify({"ok": True, "message": "Parol yangilandi. Endi kirishingiz mumkin."})


@bp.put("/profile")
@login_required
def profile():
    from flask import g
    d = request.get_json(silent=True) or {}
    name = clean_str(d.get("name"), 80)
    if len(name) < 2:
        return api_error("Ism juda qisqa.")
    db = get_db()
    db.exec("UPDATE users SET name=? WHERE id=?", (name, g.user["id"]))
    return jsonify({"user": public_user(db.one("SELECT * FROM users WHERE id=?", (g.user["id"],)))})


@bp.post("/password")
@login_required
def change_password():
    from flask import g
    d = request.get_json(silent=True) or {}
    if not verify_password(g.user["password_hash"], str(d.get("old") or "")):
        return api_error("Joriy parol noto'g'ri.", 400)
    prob = password_problem(d.get("new"))
    if prob:
        return api_error(prob)
    db = get_db()
    db.exec("UPDATE users SET password_hash=?, session_version=session_version+1 WHERE id=?",
            (hash_password(d["new"]), g.user["id"]))
    session["sv"] = g.user["session_version"] + 1  # joriy sessiya saqlanadi, boshqalari tugaydi
    return jsonify({"ok": True})
