"""Ishtirokchilar uchun ommaviy so'rovnoma sahifasi va API (kirish talab qilinmaydi)."""
import secrets

from flask import Blueprint, current_app, jsonify, make_response, request, send_from_directory

from .db import get_db, now
from .security import api_error, clean_str, rate_limit, respondent_hash

bp = Blueprint("public", __name__)
COOKIE = "tf_r"


@bp.get("/s/<slug>")
def survey_page(slug):
    return send_from_directory(current_app.static_folder, "survey.html")


def _survey(db, slug):
    return db.one("SELECT * FROM surveys WHERE slug=?", (slug,))


def _key(survey, token):
    return respondent_hash(current_app.config["SECRET_KEY"], survey["id"], "web", token)


@bp.get("/api/public/surveys/<slug>")
def public_get(slug):
    db = get_db()
    s = _survey(db, slug)
    if not s or s["delivery"] == "bot":
        return api_error("So'rovnoma topilmadi yoki saytda mavjud emas.", 404)
    qs = []
    for q in db.all("SELECT * FROM survey_questions WHERE survey_id=? ORDER BY position", (s["id"],)):
        opts = db.all("SELECT id,text FROM survey_options WHERE question_id=? ORDER BY position", (q["id"],))
        qs.append({"id": q["id"], "text": q["text"], "options": [dict(o) for o in opts]})
    token = request.cookies.get(COOKIE)
    done = bool(token) and not s["allow_multiple"] and db.one(
        "SELECT 1 FROM survey_responses WHERE survey_id=? AND respondent_key=? AND status='completed'",
        (s["id"], _key(s, token))) is not None
    return jsonify({"title": s["title"], "description": s["description"], "anonymous": bool(s["anonymous"]),
                    "closed": s["status"] != "open", "already_answered": done, "questions": qs})


@bp.post("/api/public/surveys/<slug>/respond")
def public_respond(slug):
    if not rate_limit("respond", 40, 600):
        return api_error("Juda ko'p urinish. Birozdan so'ng qayta urinib ko'ring.", 429)
    db = get_db()
    s = _survey(db, slug)
    if not s or s["delivery"] == "bot":
        return api_error("So'rovnoma topilmadi.", 404)
    if s["status"] != "open":
        return api_error("Bu so'rovnoma yopilgan.", 409)
    d = request.get_json(silent=True) or {}
    token = request.cookies.get(COOKIE) or secrets.token_urlsafe(18)
    key = _key(s, token)
    if not s["allow_multiple"] and db.one(
            "SELECT 1 FROM survey_responses WHERE survey_id=? AND respondent_key=? AND status='completed'",
            (s["id"], key)):
        return api_error("Siz bu so'rovnomaga allaqachon javob bergansiz.", 409)
    name = None
    if not s["anonymous"]:
        name = clean_str(d.get("name"), 80)
        if len(name) < 2:
            return api_error("Ismingizni kiriting.")
    answers = d.get("answers") or {}
    if not isinstance(answers, dict):
        return api_error("Javoblar noto'g'ri.")
    qs = db.all("SELECT id FROM survey_questions WHERE survey_id=?", (s["id"],))
    pairs = []
    for q in qs:
        oid = answers.get(str(q["id"]))
        try:
            oid = int(oid)
        except (TypeError, ValueError):
            return api_error("Iltimos, barcha savollarga javob bering.", 422)
        if not db.one("SELECT 1 FROM survey_options WHERE id=? AND question_id=?", (oid, q["id"])):
            return api_error("Javob varianti noto'g'ri.", 422)
        pairs.append((q["id"], oid))
    with db.tx():
        rid = db.run("INSERT INTO survey_responses(survey_id,respondent_key,telegram_id,respondent_name,source,status,"
                     "created_at,completed_at) VALUES (?,?,?,?,?,?,?,?)",
                     (s["id"], key, None, name, "web", "completed", now(), now()))
        for qid, oid in pairs:
            db.run("INSERT INTO survey_answers(response_id,question_id,option_id) VALUES (?,?,?)", (rid, qid, oid))
    resp = make_response(jsonify({"ok": True, "message": "Rahmat! Javoblaringiz qabul qilindi."}))
    resp.set_cookie(COOKIE, token, max_age=60 * 60 * 24 * 365, httponly=True, samesite="Lax",
                    secure=current_app.config["APP_BASE_URL"].startswith("https"))
    return resp
