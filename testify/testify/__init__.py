"""TESTIFY — Telegram testlari va so'rovnomalar platformasi (Flask)."""
import logging
import os
import secrets

from flask import Flask, jsonify, send_from_directory

from .db import close_db, log_error, open_db
from .security import api_error, check_csrf, load_user
from .telegram import TelegramClient


def _env_bool(name, default=False):
    v = os.environ.get(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on")


def _secret_key(data_dir):
    key = os.environ.get("SECRET_KEY")
    if key:
        return key
    path = os.path.join(data_dir, ".secret_key")  # faqat ishlab chiqish uchun qulaylik
    os.makedirs(data_dir, exist_ok=True)
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_urlsafe(48))
        os.chmod(path, 0o600)
    return open(path).read().strip()


def create_app(test_config=None):
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    data_dir = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data"))
    base = os.environ.get("APP_BASE_URL", "http://localhost:5000")
    app.config.update(
        DB_PATH=os.environ.get("TESTIFY_DB", os.path.join(data_dir, "testify.db")),
        SECRET_KEY=_secret_key(data_dir) if not (test_config or {}).get("SECRET_KEY") else test_config["SECRET_KEY"],
        APP_BASE_URL=base,
        DEV_MODE=_env_bool("TESTIFY_DEV", False),
        EMAIL_VERIFICATION_REQUIRED=_env_bool("EMAIL_VERIFICATION_REQUIRED", True),
        ADMIN_EMAIL=os.environ.get("ADMIN_EMAIL", ""),
        BOT_TOKEN=os.environ.get("BOT_TOKEN", ""),
        BOT_USERNAME=os.environ.get("BOT_USERNAME", ""),
        BOT_POLLING=_env_bool("BOT_POLLING", True),
        SEND_DELAY=float(os.environ.get("SEND_DELAY", "1.2")),
        SMTP_HOST=os.environ.get("SMTP_HOST", ""),
        SMTP_PORT=os.environ.get("SMTP_PORT", "587"),
        SMTP_USER=os.environ.get("SMTP_USER", ""),
        SMTP_PASSWORD=os.environ.get("SMTP_PASSWORD", ""),
        MAIL_FROM=os.environ.get("MAIL_FROM", "TESTIFY <no-reply@localhost>"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=base.startswith("https"),
        PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 14,
        MAX_CONTENT_LENGTH=1024 * 1024,
        JSON_AS_ASCII=False,
    )
    if test_config:
        app.config.update(test_config)
    app.logger.setLevel(logging.INFO)

    app.extensions["tg"] = app.config.pop("TG_CLIENT", None) or TelegramClient(app.config["BOT_TOKEN"])

    db = open_db(app.config["DB_PATH"])
    from .sender import recover_stuck
    recover_stuck(db)
    db.close()

    app.teardown_appcontext(close_db)

    from . import (routes_admin, routes_auth, routes_content, routes_public, routes_telegram)
    for m in (routes_auth, routes_content, routes_telegram, routes_admin, routes_public):
        app.register_blueprint(m.bp)

    @app.before_request
    def _guard():
        load_user()
        return check_csrf()

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' https://cdnjs.cloudflare.com; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        if resp.mimetype == "application/json" or resp.mimetype == "text/html":
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(404)
    def _404(e):
        from flask import request
        if request.path.startswith("/api/"):
            return api_error("Topilmadi.", 404)
        return send_from_directory(app.static_folder, "index.html")

    @app.errorhandler(405)
    def _405(e):
        return api_error("Bu usul qo'llab-quvvatlanmaydi.", 405)

    @app.errorhandler(413)
    def _413(e):
        return api_error("So'rov hajmi juda katta.", 413)

    @app.errorhandler(Exception)
    def _500(e):
        from werkzeug.exceptions import HTTPException
        if isinstance(e, HTTPException):
            return api_error(e.description, e.code)
        app.logger.exception("Kutilmagan xato")
        try:
            from .db import DB
            d = DB(app.config["DB_PATH"])
            log_error(d, "web", repr(e))
            d.close()
        except Exception:  # noqa: BLE001
            pass
        return api_error("Ichki xatolik yuz berdi. Keyinroq qayta urinib ko'ring.", 500)

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/sw.js")
    def sw():
        r = send_from_directory(app.static_folder, "sw.js", mimetype="text/javascript")
        r.headers["Service-Worker-Allowed"] = "/"
        return r

    @app.get("/healthz")
    def health():
        return jsonify({"ok": True})

    @app.cli.command("make-admin")
    def make_admin():
        """flask --app testify make-admin <email>"""
        import click
        email = click.prompt("Email").strip().lower()
        d = open_db(app.config["DB_PATH"])
        n = d.exec("UPDATE users SET role='admin', email_verified=1 WHERE email=?", (email,))
        click.echo("Administrator qilindi." if n else "Bunday foydalanuvchi yo'q.")

    # Telegram botni (long polling) fonda ishga tushiramiz
    if app.config["BOT_POLLING"] and not app.config.get("TESTING"):
        from .bot import start_bot
        start_bot(app)

    return app