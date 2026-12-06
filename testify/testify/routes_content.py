"""Testlar, so'rovnomalar, matn tahlili va statistika."""
import json
import secrets

from flask import Blueprint, g, jsonify, request

from .db import get_db, now
from .parser import MAX_OPTIONS, attach_issues, normalize_questions, parse_text
from .security import api_error, clean_str, login_required

bp = Blueprint("content", __name__, url_prefix="/api")

MAX_QUESTIONS = 500
MAX_TEXT = 200_000


# ============================== TESTLAR =====================================
def load_test(db, test_id, user_id=None):
    t = db.one("SELECT * FROM tests WHERE id=?" + (" AND user_id=?" if user_id else ""),
               (test_id, user_id) if user_id else (test_id,))
    if not t:
        return None
    qs = []
    for q in db.all("SELECT * FROM questions WHERE test_id=? ORDER BY position", (test_id,)):
        opts = db.all("SELECT text,is_correct FROM answers WHERE question_id=? ORDER BY position", (q["id"],))
        qs.append({"id": q["id"], "text": q["text"], "explanation": q["explanation"],
                   "options": [{"text": o["text"], "correct": bool(o["is_correct"])} for o in opts]})
    attach_issues(qs)
    return {"id": t["id"], "title": t["title"], "description": t["description"], "created_at": t["created_at"],
            "updated_at": t["updated_at"], "questions": qs,
            "valid": bool(qs) and all(not any(i["level"] == "error" for i in q["issues"]) for q in qs)}


def _store_questions(db, test_id, questions):
    db.exec("DELETE FROM questions WHERE test_id=?", (test_id,))
    for pos, q in enumerate(questions):
        qid = db.run("INSERT INTO questions(test_id,position,text,explanation) VALUES (?,?,?,?)",
                     (test_id, pos, q["text"], q["explanation"]))
        for op, o in enumerate(q["options"][:MAX_OPTIONS + 10]):
            db.run("INSERT INTO answers(question_id,position,text,is_correct) VALUES (?,?,?,?)",
                   (qid, op, o["text"], 1 if o["correct"] else 0))


def _test_input(d):
    title = clean_str(d.get("title"), 150)
    if not title:
        return None, None, api_error("Test nomini kiriting.")
    questions = normalize_questions(d.get("questions"))
    if not questions:
        return None, None, api_error("Kamida bitta savol kiriting.")
    if len(questions) > MAX_QUESTIONS:
        return None, None, api_error(f"Bitta testda {MAX_QUESTIONS} tadan ko'p savol bo'lmasligi kerak.")
    for q in questions:  # bazaga juda uzun matn yozilishidan himoya
        q["text"], q["explanation"] = q["text"][:1000], q["explanation"][:1000]
        q["options"] = [{"text": o["text"][:500], "correct": o["correct"]} for o in q["options"][:30]]
    return title, questions, None


@bp.post("/parse")
@login_required
def parse():
    d = request.get_json(silent=True) or {}
    text = str(d.get("text") or "")
    if len(text) > MAX_TEXT:
        return api_error("Matn juda uzun.", 413)
    qs = parse_text(text)
    return jsonify({"questions": qs, "count": len(qs)})


@bp.get("/tests")
@login_required
def tests_list():
    rows = get_db().all(
        "SELECT t.id,t.title,t.description,t.created_at,t.updated_at,"
        " (SELECT COUNT(*) FROM questions q WHERE q.test_id=t.id) AS question_count,"
        " (SELECT COUNT(*) FROM send_history h WHERE h.kind='test' AND h.ref_id=t.id AND h.sent>0) AS send_count"
        " FROM tests t WHERE t.user_id=? ORDER BY t.updated_at DESC, t.id DESC", (g.user["id"],))
    return jsonify({"tests": [dict(r) for r in rows]})


@bp.post("/tests")
@login_required
def tests_create():
    title, questions, err = _test_input(request.get_json(silent=True) or {})
    if err:
        return err
    db = get_db()
    with db.tx():
        tid = db.run("INSERT INTO tests(user_id,title,description,created_at,updated_at) VALUES (?,?,?,?,?)",
                     (g.user["id"], title, clean_str((request.get_json() or {}).get("description"), 1000), now(), now()))
        _store_questions(db, tid, questions)
    return jsonify({"test": load_test(db, tid)}), 201


@bp.get("/tests/<int:tid>")
@login_required
def tests_get(tid):
    t = load_test(get_db(), tid, g.user["id"])
    return jsonify({"test": t}) if t else api_error("Test topilmadi.", 404)


@bp.put("/tests/<int:tid>")
@login_required
def tests_update(tid):
    db = get_db()
    if not db.one("SELECT id FROM tests WHERE id=? AND user_id=?", (tid, g.user["id"])):
        return api_error("Test topilmadi.", 404)
    d = request.get_json(silent=True) or {}
    title, questions, err = _test_input(d)
    if err:
        return err
    with db.tx():
        db.exec("UPDATE tests SET title=?, description=?, updated_at=? WHERE id=?",
                (title, clean_str(d.get("description"), 1000), now(), tid))
        _store_questions(db, tid, questions)
    return jsonify({"test": load_test(db, tid)})


@bp.delete("/tests/<int:tid>")
@login_required
def tests_delete(tid):
    n = get_db().exec("DELETE FROM tests WHERE id=? AND user_id=?", (tid, g.user["id"]))
    return jsonify({"ok": True}) if n else api_error("Test topilmadi.", 404)


@bp.post("/tests/<int:tid>/duplicate")
@login_required
def tests_duplicate(tid):
    db = get_db()
    t = load_test(db, tid, g.user["id"])
    if not t:
        return api_error("Test topilmadi.", 404)
    with db.tx():
        nid = db.run("INSERT INTO tests(user_id,title,description,created_at,updated_at) VALUES (?,?,?,?,?)",
                     (g.user["id"], (t["title"] + " (nusxa)")[:150], t["description"], now(), now()))
        _store_questions(db, nid, normalize_questions(t["questions"]))
    return jsonify({"test": load_test(db, nid)}), 201


@bp.get("/tests/<int:tid>/stats")
@login_required
def tests_stats(tid):
    """Telegram quiz so'rovlari bo'yicha statistika (bot yuborgan so'rovlarning yangilanishlaridan)."""
    db = get_db()
    t = load_test(db, tid, g.user["id"])
    if not t:
        return api_error("Test topilmadi.", 404)
    sends = db.all("SELECT id,chat_title,created_at,status,sent,total FROM send_history "
                   "WHERE kind='test' AND ref_id=? AND user_id=? ORDER BY id DESC", (tid, g.user["id"]))
    out = []
    for s in sends:
        qs = []
        for it in db.all("SELECT it.*, q.id AS qid FROM send_items it LEFT JOIN questions q ON q.id=it.question_id "
                         "WHERE it.send_id=? ORDER BY it.position", (s["id"],)):
            payload = json.loads(it["payload"])
            counts = json.loads(it["option_counts"]) if it["option_counts"] else [0] * len(payload["options"])
            total = it["voter_total"]
            qs.append({"label": payload["question"], "status": it["status"], "total": total,
                       "options": [{"text": o, "count": c, "percent": round(100 * c / total, 1) if total else 0,
                                    "correct": i == payload["correct"]}
                                   for i, (o, c) in enumerate(zip(payload["options"], counts))],
                       "correct_percent": round(100 * counts[payload["correct"]] / total, 1) if total else 0})
        out.append({"send": dict(s), "questions": qs})
    return jsonify({"test": {"id": t["id"], "title": t["title"]}, "sends": out})


# ============================== SO'ROVNOMALAR ===============================
def survey_row_public(s):
    return {"id": s["id"], "slug": s["slug"], "title": s["title"], "description": s["description"],
            "anonymous": bool(s["anonymous"]), "allow_multiple": bool(s["allow_multiple"]),
            "delivery": s["delivery"], "status": s["status"], "created_at": s["created_at"],
            "updated_at": s["updated_at"]}


def load_survey(db, sid, user_id=None):
    s = db.one("SELECT * FROM surveys WHERE id=?" + (" AND user_id=?" if user_id else ""),
               (sid, user_id) if user_id else (sid,))
    if not s:
        return None
    out = survey_row_public(s)
    out["questions"] = []
    for q in db.all("SELECT * FROM survey_questions WHERE survey_id=? ORDER BY position", (sid,)):
        opts = db.all("SELECT id,text FROM survey_options WHERE question_id=? ORDER BY position", (q["id"],))
        out["questions"].append({"id": q["id"], "text": q["text"],
                                 "options": [{"id": o["id"], "text": o["text"]} for o in opts]})
    out["response_count"] = db.one(
        "SELECT COUNT(*) c FROM survey_responses WHERE survey_id=? AND status='completed'", (sid,))["c"]
    return out


def _survey_input(d, structure_required=True):
    title = clean_str(d.get("title"), 150)
    if not title:
        return None, api_error("So'rovnoma nomini kiriting.")
    delivery = d.get("delivery", "both")
    if delivery not in ("bot", "link", "both"):
        return None, api_error("Tarqatish usuli noto'g'ri.")
    status = d.get("status", "open")
    if status not in ("open", "closed"):
        return None, api_error("Holat noto'g'ri.")
    qs = []
    for q in d.get("questions") or []:
        text = clean_str(q.get("text") if isinstance(q, dict) else "", 300)
        opts = []
        for o in (q.get("options") or []) if isinstance(q, dict) else []:
            ot = clean_str(o.get("text") if isinstance(o, dict) else o, 100)
            if ot:
                opts.append(ot)
        if not text:
            return None, api_error("Barcha savollar matnini to'ldiring.")
        if len(opts) < 2:
            return None, api_error(f"«{text[:40]}» savoli uchun kamida 2 ta variant kerak.")
        if len(opts) > 12:
            return None, api_error("Bitta savolda 12 tadan ko'p variant bo'lmasligi kerak.")
        qs.append({"text": text, "options": opts})
    if structure_required and not qs:
        return None, api_error("Kamida bitta savol kiriting.")
    if len(qs) > 100:
        return None, api_error("Savollar soni 100 tadan oshmasligi kerak.")
    return {"title": title, "description": clean_str(d.get("description"), 1000), "delivery": delivery,
            "status": status, "anonymous": 1 if d.get("anonymous", True) else 0,
            "allow_multiple": 1 if d.get("allow_multiple") else 0, "questions": qs}, None


def _store_survey_questions(db, sid, qs):
    for pos, q in enumerate(qs):
        qid = db.run("INSERT INTO survey_questions(survey_id,position,text) VALUES (?,?,?)", (sid, pos, q["text"]))
        for op, ot in enumerate(q["options"]):
            db.run("INSERT INTO survey_options(question_id,position,text) VALUES (?,?,?)", (qid, op, ot))


@bp.get("/surveys")
@login_required
def surveys_list():
    rows = get_db().all(
        "SELECT s.*, (SELECT COUNT(*) FROM survey_questions q WHERE q.survey_id=s.id) AS question_count,"
        " (SELECT COUNT(*) FROM survey_responses r WHERE r.survey_id=s.id AND r.status='completed') AS response_count"
        " FROM surveys s WHERE s.user_id=? ORDER BY s.updated_at DESC, s.id DESC", (g.user["id"],))
    return jsonify({"surveys": [dict(survey_row_public(r), question_count=r["question_count"],
                                     response_count=r["response_count"]) for r in rows]})


@bp.post("/surveys")
@login_required
def surveys_create():
    data, err = _survey_input(request.get_json(silent=True) or {})
    if err:
        return err
    db = get_db()
    with db.tx():
        sid = db.run("INSERT INTO surveys(user_id,slug,title,description,anonymous,allow_multiple,delivery,status,"
                     "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (g.user["id"], secrets.token_urlsafe(7), data["title"], data["description"], data["anonymous"],
                      data["allow_multiple"], data["delivery"], data["status"], now(), now()))
        _store_survey_questions(db, sid, data["questions"])
    return jsonify({"survey": load_survey(db, sid)}), 201


@bp.get("/surveys/<int:sid>")
@login_required
def surveys_get(sid):
    s = load_survey(get_db(), sid, g.user["id"])
    return jsonify({"survey": s}) if s else api_error("So'rovnoma topilmadi.", 404)


@bp.put("/surveys/<int:sid>")
@login_required
def surveys_update(sid):
    db = get_db()
    cur = load_survey(db, sid, g.user["id"])
    if not cur:
        return api_error("So'rovnoma topilmadi.", 404)
    d = request.get_json(silent=True) or {}
    data, err = _survey_input(d, structure_required=cur["response_count"] == 0)
    if err:
        return err
    with db.tx():
        responses = db.one("SELECT COUNT(*) c FROM survey_responses WHERE survey_id=?", (sid,))["c"]
        if data["questions"]:
            same = [[q["text"], [o["text"] for o in q["options"]]] for q in cur["questions"]] == \
                   [[q["text"], q["options"]] for q in data["questions"]]
            if responses and not same:
                return api_error("Javoblar kelgan so'rovnomaning savollarini o'zgartirib bo'lmaydi. "
                                 "Nusxa olib, yangisini yarating.", 409)
            if not responses:
                db.exec("DELETE FROM survey_questions WHERE survey_id=?", (sid,))
                _store_survey_questions(db, sid, data["questions"])
        db.exec("UPDATE surveys SET title=?, description=?, anonymous=?, allow_multiple=?, delivery=?, status=?,"
                " updated_at=? WHERE id=?",
                (data["title"], data["description"], data["anonymous"], data["allow_multiple"], data["delivery"],
                 data["status"], now(), sid))
    return jsonify({"survey": load_survey(db, sid)})


@bp.delete("/surveys/<int:sid>")
@login_required
def surveys_delete(sid):
    n = get_db().exec("DELETE FROM surveys WHERE id=? AND user_id=?", (sid, g.user["id"]))
    return jsonify({"ok": True}) if n else api_error("So'rovnoma topilmadi.", 404)


@bp.post("/surveys/<int:sid>/duplicate")
@login_required
def surveys_duplicate(sid):
    db = get_db()
    s = load_survey(db, sid, g.user["id"])
    if not s:
        return api_error("So'rovnoma topilmadi.", 404)
    with db.tx():
        nid = db.run("INSERT INTO surveys(user_id,slug,title,description,anonymous,allow_multiple,delivery,status,"
                     "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (g.user["id"], secrets.token_urlsafe(7), (s["title"] + " (nusxa)")[:150], s["description"],
                      int(s["anonymous"]), int(s["allow_multiple"]), s["delivery"], "open", now(), now()))
        _store_survey_questions(db, nid, [{"text": q["text"], "options": [o["text"] for o in q["options"]]}
                                          for q in s["questions"]])
    return jsonify({"survey": load_survey(db, nid)}), 201


def survey_stats(db, sid):
    qs = []
    total = db.one("SELECT COUNT(*) c FROM survey_responses WHERE survey_id=? AND status='completed'", (sid,))["c"]
    for q in db.all("SELECT * FROM survey_questions WHERE survey_id=? ORDER BY position", (sid,)):
        opts = db.all(
            "SELECT o.id,o.text,(SELECT COUNT(*) FROM survey_answers a JOIN survey_responses r ON r.id=a.response_id"
            " WHERE a.option_id=o.id AND r.status='completed') AS cnt"
            " FROM survey_options o WHERE o.question_id=? ORDER BY o.position", (q["id"],))
        answered = sum(o["cnt"] for o in opts)
        top = max((o["cnt"] for o in opts), default=0)
        qs.append({"id": q["id"], "text": q["text"], "answered": answered,
                   "options": [{"id": o["id"], "text": o["text"], "count": o["cnt"],
                                "percent": round(100 * o["cnt"] / answered, 1) if answered else 0,
                                "top": bool(answered) and o["cnt"] == top} for o in opts]})
    return {"total": total, "questions": qs}


@bp.get("/surveys/<int:sid>/stats")
@login_required
def surveys_stats(sid):
    db = get_db()
    s = load_survey(db, sid, g.user["id"])
    if not s:
        return api_error("So'rovnoma topilmadi.", 404)
    out = survey_stats(db, sid)
    by_source = db.all("SELECT source, COUNT(*) c FROM survey_responses WHERE survey_id=? AND status='completed' "
                       "GROUP BY source", (sid,))
    out["by_source"] = {r["source"]: r["c"] for r in by_source}
    out["survey"] = {k: s[k] for k in ("id", "title", "anonymous", "status", "slug")}
    return jsonify(out)


@bp.get("/surveys/<int:sid>/responses")
@login_required
def surveys_responses(sid):
    """Shaxsiy javoblar faqat anonim bo'lmagan so'rovnomalarda ko'rsatiladi."""
    db = get_db()
    s = load_survey(db, sid, g.user["id"])
    if not s:
        return api_error("So'rovnoma topilmadi.", 404)
    if s["anonymous"]:
        return api_error("Bu so'rovnoma anonim: shaxsiy javoblar saqlanmaydi.", 403)
    rows = []
    for r in db.all("SELECT * FROM survey_responses WHERE survey_id=? AND status='completed' ORDER BY id DESC LIMIT 500",
                    (sid,)):
        ans = db.all("SELECT q.text AS q, o.text AS a FROM survey_answers a "
                     "JOIN survey_questions q ON q.id=a.question_id JOIN survey_options o ON o.id=a.option_id "
                     "WHERE a.response_id=? ORDER BY q.position", (r["id"],))
        rows.append({"id": r["id"], "name": r["respondent_name"] or "—", "source": r["source"],
                     "completed_at": r["completed_at"], "answers": [dict(a) for a in ans]})
    return jsonify({"responses": rows})
