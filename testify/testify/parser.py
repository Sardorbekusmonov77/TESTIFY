"""Matndan savollar, variantlar va to'g'ri javoblarni ajratish hamda tekshirish."""
import re

MAX_Q = 300        # Telegram quiz savoli
MAX_OPT = 100      # variant
MAX_EXPL = 200     # izoh
MAX_OPTIONS = 10

CYR = {"А": "A", "В": "B", "С": "C", "Д": "D", "Е": "E", "а": "a", "в": "b", "с": "c", "д": "d", "е": "e"}

LEAD_MARK = r"[\*\+✓✔✅]"
OPT_RE = re.compile(r"^\s*(?:" + LEAD_MARK + r"\s*)?\(?([A-Ja-jАВСДЕавсде])[\)\.]\s*(.*\S)\s*$")
NUM_RE = re.compile(r"^\s*(?:savol\s*)?(\d{1,4})\s*[\.\)\-:]\s+(.+?)\s*$", re.I)
ANS_RE = re.compile(
    r"^\s*(?:(?:to['’ʻ`]*g['’ʻ`]*ri|правильный)\s+)?(?:javob|answer|ответ)\s*[:=\-]\s*\(?([A-Ja-jАВСДЕавсде])\)?[\)\.]?\s*$",
    re.I)
EXPL_RE = re.compile(r"^\s*(?:izoh|tushuntirish|sharh|explanation)\s*[:\-]\s*(.+?)\s*$", re.I)
TRAIL_MARK = re.compile(r"\s*(?:\*+|✓|✔|✅|\(\s*to['’ʻ`]*g['’ʻ`]*ri\s*\))\s*$", re.I)
LEAD_ONLY = re.compile(r"^\s*(" + LEAD_MARK + r")")


def _letter_index(ch):
    ch = CYR.get(ch, ch).upper()
    return ord(ch) - 65


def _split_marker(raw_line, text):
    """Variant matnidan to'g'ri javob belgisini ajratadi."""
    correct = bool(LEAD_ONLY.match(raw_line))
    if TRAIL_MARK.search(text):
        correct = True
        text = TRAIL_MARK.sub("", text)
    return text.strip(), correct


def parse_text(text):
    qs = []
    cur = None

    def new_q(qtext):
        nonlocal cur
        cur = {"text": qtext.strip(), "explanation": "", "options": [], "_closed": False}
        qs.append(cur)

    for raw in (text or "").replace("\r", "").split("\n"):
        line = raw.strip()
        if not line:
            if cur and cur["options"]:
                cur["_closed"] = True
            continue

        m = ANS_RE.match(line)
        if m and cur and cur["options"]:
            idx = _letter_index(m.group(1))
            for i, o in enumerate(cur["options"]):
                o["correct"] = (i == idx)
            continue

        m = EXPL_RE.match(line)
        if m and cur:
            cur["explanation"] = m.group(1)
            cur["_closed"] = True
            continue

        m = OPT_RE.match(line)
        if m:
            if cur is None:
                new_q("")
            opt_text, correct = _split_marker(line, m.group(2))
            cur["options"].append({"text": opt_text, "correct": correct})
            cur["_closed"] = False
            continue

        m = NUM_RE.match(line)
        if m:
            new_q(m.group(2))
            continue

        # oddiy matn
        if cur is None or cur["_closed"]:
            new_q(line)
        elif cur["options"]:
            last = cur["options"][-1]
            clean, mark = _split_marker(line, line)
            last["text"] = (last["text"] + " " + clean).strip()
            last["correct"] = last["correct"] or mark
        else:
            cur["text"] = (cur["text"] + " " + line).strip()

    out = []
    for q in qs:
        q.pop("_closed", None)
        out.append(q)
    return attach_issues(out)


def validate_question(q):
    """Savol muammolari ro'yxati: [{code, level, msg}]. level=error yuborishga to'sqinlik qiladi."""
    issues = []
    text = (q.get("text") or "").strip()
    opts = q.get("options") or []
    if not text:
        issues.append({"code": "empty_text", "level": "error", "msg": "Savol matni bo'sh."})
    elif len(text) > MAX_Q:
        issues.append({"code": "q_too_long", "level": "error",
                       "msg": f"Savol matni {len(text)} belgi; Telegram quiz uchun {MAX_Q} tadan oshmasligi kerak."})
    if len(opts) < 2:
        issues.append({"code": "few_options", "level": "error", "msg": "Kamida 2 ta javob varianti kerak."})
    if len(opts) > MAX_OPTIONS:
        issues.append({"code": "many_options", "level": "error",
                       "msg": f"Variantlar {len(opts)} ta; Telegram {MAX_OPTIONS} tagacha ruxsat beradi."})
    for i, o in enumerate(opts):
        t = (o.get("text") or "").strip()
        if not t:
            issues.append({"code": "empty_option", "level": "error", "msg": f"{i + 1}-variant matni bo'sh."})
        elif len(t) > MAX_OPT:
            issues.append({"code": "opt_too_long", "level": "error",
                           "msg": f"{i + 1}-variant {len(t)} belgi; {MAX_OPT} tadan oshmasligi kerak."})
    n_correct = sum(1 for o in opts if o.get("correct"))
    if opts and n_correct == 0:
        issues.append({"code": "no_correct", "level": "error", "msg": "To'g'ri javob belgilanmagan."})
    if n_correct > 1:
        issues.append({"code": "multi_correct", "level": "error",
                       "msg": "Quiz so'rovida faqat bitta to'g'ri javob bo'lishi mumkin."})
    if len((q.get("explanation") or "").strip()) > MAX_EXPL:
        issues.append({"code": "expl_too_long", "level": "error", "msg": f"Izoh {MAX_EXPL} belgidan oshmasligi kerak."})
    return issues


def attach_issues(questions):
    for q in questions:
        q["issues"] = validate_question(q)
    return questions


def normalize_questions(raw):
    """Mijozdan kelgan savollarni tozalaydi (faqat kerakli maydonlar, matnlar qirqiladi)."""
    out = []
    for q in raw or []:
        if not isinstance(q, dict):
            continue
        opts = []
        for o in q.get("options") or []:
            if isinstance(o, dict):
                opts.append({"text": str(o.get("text", "")).strip(), "correct": bool(o.get("correct"))})
        out.append({"text": str(q.get("text", "")).strip(),
                    "explanation": str(q.get("explanation", "") or "").strip(),
                    "options": opts})
    return out
