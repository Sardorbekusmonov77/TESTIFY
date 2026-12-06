"""Xavfsizlik yordamchilari: parol, tokenlar, ruxsatlar, CSRF, tezlik cheklovi."""
import hashlib
import hmac
import re
import secrets
import threading
import time
from functools import wraps

from flask import abort, current_app, g, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db, now

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")


def api_error(message, status=400, **extra):
    resp = jsonify({"error": message, **extra})
    resp.status_code = status
    return resp


def hash_password(pw):
    return generate_password_hash(pw, method="scrypt")


def verify_password(h, pw):
    return check_password_hash(h, pw)


def password_problem(pw):
    if not isinstance(pw, str) or len(pw) < 8:
        return "Parol kamida 8 belgidan iborat bo'lishi kerak."
    if len(pw) > 128:
        return "Parol juda uzun."
    if pw.isdigit() or pw.isalpha():
        return "Parolda harf ham, raqam ham bo'lishi kerak."
    return None


def new_token(nbytes=24):
    return secrets.token_urlsafe(nbytes)


def hash_token(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


def issue_token(db, user_id, kind, ttl_seconds):
    """Bir martalik token yaratadi; xuddi shu turdagi eski ishlatilmaganlarini bekor qiladi."""
    db.exec("UPDATE tokens SET used_at=? WHERE user_id=? AND kind=? AND used_at IS NULL", (now(), user_id, kind))
    tok = new_token()
    db.run("INSERT INTO tokens(user_id,kind,token_hash,expires_at) VALUES (?,?,?,?)",
           (user_id, kind, hash_token(tok), now(ttl_seconds)))
    return tok


def consume_token(db, tok, kind):
    """Yaroqli bo'lsa tokenni ishlatilgan deb belgilab, user_id qaytaradi."""
    if not isinstance(tok, str) or not tok:
        return None
    row = db.one("SELECT * FROM tokens WHERE token_hash=? AND kind=? AND used_at IS NULL", (hash_token(tok), kind))
    if not row or row["expires_at"] < now():
        return None
    # poyga holatidan himoya: faqat bitta so'rov muvaffaqiyatli bo'ladi
    if db.exec("UPDATE tokens SET used_at=? WHERE id=? AND used_at IS NULL", (now(), row["id"])) != 1:
        return None
    return row["user_id"]


def respondent_hash(secret, *parts):
    msg = ":".join(str(p) for p in parts).encode()
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


# ---- joriy foydalanuvchi ---------------------------------------------------
def load_user():
    if "user" in g:
        return g.user
    g.user = None
    uid = session.get("uid")
    if uid:
        u = get_db().one("SELECT * FROM users WHERE id=?", (uid,))
        if u and u["is_active"] and u["session_version"] == session.get("sv"):
            g.user = u
        else:
            session.clear()
    return g.user


def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not load_user():
            return api_error("Tizimga kiring.", 401)
        return fn(*a, **kw)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        u = load_user()
        if not u:
            return api_error("Tizimga kiring.", 401)
        if u["role"] != "admin":  # ruxsat backendda tekshiriladi
            return api_error("Bu amal uchun ruxsat yo'q.", 403)
        return fn(*a, **kw)
    return wrapper


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def check_csrf():
    """Sessiya bilan ishlovchi o'zgartiruvchi so'rovlar uchun CSRF tokeni talab qilinadi."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    if request.path.startswith("/api/public/"):
        return None  # sessiyasiz ommaviy endpointlar
    if request.path in ("/api/auth/login", "/api/auth/register", "/api/auth/forgot",
                        "/api/auth/reset", "/api/auth/verify", "/api/auth/resend"):
        return None  # sessiya hali yo'q; ular ma'lumot kiritish formalari
    sent = request.headers.get("X-CSRF-Token", "")
    if not session.get("csrf") or not hmac.compare_digest(sent, session["csrf"]):
        return api_error("Xavfsizlik tokeni noto'g'ri. Sahifani yangilang.", 403)
    return None


# ---- tezlik cheklovi (xotirada; bitta jarayon uchun yetarli) ----------------
class RateLimiter:
    def __init__(self):
        self.hits = {}
        self.lock = threading.Lock()

    def allow(self, key, limit, window):
        t = time.time()
        with self.lock:
            arr = [x for x in self.hits.get(key, []) if t - x < window]
            if len(arr) >= limit:
                self.hits[key] = arr
                return False
            arr.append(t)
            self.hits[key] = arr
            if len(self.hits) > 20000:
                self.hits = {k: v for k, v in self.hits.items() if v and t - v[-1] < window}
            return True


limiter = RateLimiter()


def rate_limit(name, limit, window):
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "?").split(",")[0].strip()
    if current_app.config.get("TESTING_NO_LIMIT"):
        return True
    return limiter.allow(f"{name}:{ip}", limit, window)


def clean_str(v, maxlen):
    return str(v or "").strip()[:maxlen]
