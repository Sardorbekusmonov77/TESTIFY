import json

from testify.bot import process_update
from testify.db import DB
from testify.telegram import TelegramError

QUIZ = "1. Poytaxt?\nA) Samarqand\nB) Toshkent *\nC) Buxoro\n\n2. 2+2?\nA) 3\nB) 4 *\nC) 5\n\n3. Rang?\nA) Qizil *\nB) Ko'k"


def make_test(c, title="Geografiya", text=QUIZ):
    qs = c.post("/api/parse", {"text": text}, expect=200).get_json()["questions"]
    return c.post("/api/tests", {"title": title, "questions": qs}, expect=201).get_json()["test"]


def link_telegram(app, client, tg_id=1001, username="ali_tg"):
    """Haqiqiy oqim: sayt havola beradi -> bot /start oladi."""
    url = client.post("/api/telegram/link", expect=200).get_json()["url"]
    token = url.split("start=link_")[1]
    db = DB(app.config["DB_PATH"])
    process_update(app, db, {"update_id": 1, "message": {"chat": {"id": tg_id, "type": "private"},
                                                         "from": {"id": tg_id, "first_name": "Ali", "username": username},
                                                         "text": f"/start link_{token}"}})
    db.close()
    return token


# ---------------------------------------------------------------- auth
def test_register_login_logout_and_permissions(client, make_client):
    r = client.post("/api/auth/register", {"name": "Ali", "email": "a@x.uz", "password": "parol1234"}, expect=200)
    tok = r.get_json()["dev_link"].split("token=")[1]
    client.post("/api/auth/login", {"email": "a@x.uz", "password": "parol1234"}, expect=403)  # tasdiqlanmagan
    client.post("/api/auth/verify", {"token": tok}, expect=200)
    client.post("/api/auth/verify", {"token": tok}, expect=400)                              # bir martalik
    client.post("/api/auth/login", {"email": "a@x.uz", "password": "xato"}, expect=401)
    r = client.post("/api/auth/login", {"email": "a@x.uz", "password": "parol1234"}, expect=200)
    client.csrf = r.get_json()["csrf"]
    assert client.get("/api/auth/me").get_json()["user"]["email"] == "a@x.uz"
    client.get("/api/admin/stats", expect=403)  # oddiy foydalanuvchi admin funksiyalariga kira olmaydi
    client.post("/api/auth/logout", expect=200)
    client.get("/api/tests", expect=401)


def test_weak_password_and_csrf(client):
    client.post("/api/auth/register", {"name": "Ali", "email": "a@x.uz", "password": "12345678"}, expect=400)
    client.register_login()
    saved = client.csrf
    client.csrf = "yolg'on"
    client.post("/api/tests", {"title": "x", "questions": []}, expect=403)
    client.csrf = saved


def test_password_reset(client):
    client.register_login("a@x.uz")
    client.post("/api/auth/logout")
    r = client.post("/api/auth/forgot", {"email": "a@x.uz"}, expect=200).get_json()
    tok = r["dev_link"].split("token=")[1]
    client.post("/api/auth/reset", {"token": tok, "password": "yangi5678x"}, expect=200)
    client.post("/api/auth/login", {"email": "a@x.uz", "password": "parol1234"}, expect=401)
    client.post("/api/auth/login", {"email": "a@x.uz", "password": "yangi5678x"}, expect=200)
    # mavjud bo'lmagan email: bir xil javob
    assert client.post("/api/auth/forgot", {"email": "yo'q@x.uz"}, expect=200).get_json()["ok"]


# ---------------------------------------------------------------- tests CRUD
def test_test_crud_and_isolation(client, make_client):
    client.register_login("a@x.uz")
    t = make_test(client)
    assert len(t["questions"]) == 3 and t["valid"]
    other = make_client()
    other.register_login("b@x.uz")
    other.get(f"/api/tests/{t['id']}", expect=404)
    other.put(f"/api/tests/{t['id']}", {"title": "x", "questions": t["questions"]}, expect=404)
    other.delete(f"/api/tests/{t['id']}", expect=404)
    assert other.get("/api/tests").get_json()["tests"] == []

    t["questions"][0]["options"] = t["questions"][0]["options"][:1]
    t2 = client.put(f"/api/tests/{t['id']}", {"title": "Yangi", "questions": t["questions"]}, expect=200).get_json()["test"]
    assert t2["title"] == "Yangi" and not t2["valid"]
    assert any(i["code"] == "few_options" for i in t2["questions"][0]["issues"])
    dup = client.post(f"/api/tests/{t['id']}/duplicate", expect=201).get_json()["test"]
    assert dup["title"].endswith("(nusxa)")
    client.delete(f"/api/tests/{t['id']}", expect=200)
    assert len(client.get("/api/tests").get_json()["tests"]) == 1


# ---------------------------------------------------------------- telegram
def test_link_flow_single_use_and_unique(app, client, make_client):
    client.register_login("a@x.uz")
    assert client.get("/api/telegram/status").get_json()["linked"] is False
    token = link_telegram(app, client)
    st = client.get("/api/telegram/status").get_json()
    assert st["linked"] and st["username"] == "ali_tg"
    # token qayta ishlatilmaydi
    db = DB(app.config["DB_PATH"])
    from testify.security import consume_token
    assert consume_token(db, token, "tglink") is None
    # bitta Telegram akkaunti — bitta hisob
    c2 = make_client()
    c2.register_login("b@x.uz")
    link_telegram(app, c2, tg_id=1001)
    assert c2.get("/api/telegram/status").get_json()["linked"] is False
    # sessiya tugashi bog'lanishni bekor qilmaydi
    client.post("/api/auth/logout")
    r = client.post("/api/auth/login", {"email": "a@x.uz", "password": "parol1234"}, expect=200)
    client.csrf = r.get_json()["csrf"]
    assert client.get("/api/telegram/status").get_json()["linked"]
    client.delete("/api/telegram/link", expect=200)
    assert client.get("/api/telegram/status").get_json()["linked"] is False
    db.close()


def test_add_chat_permissions(app, client, tg):
    client.register_login("a@x.uz")
    client.post("/api/chats", {"chat": "@mygroup"}, expect=409)  # telegram ulanmagan
    link_telegram(app, client, tg_id=1001)
    tg.add_chat(-100, "supergroup", "Guruh", "mygroup", admins=(1001,))
    tg.add_chat(-200, "channel", "Kanal", "mychan", bot_status="administrator", can_post=False, admins=(1001,))
    tg.add_chat(-300, "supergroup", "Begona", "other", admins=(5555,))
    assert client.post("/api/chats", {"chat": "@mygroup"}, expect=201).get_json()["chat"]["title"] == "Guruh"
    assert "post" in client.post("/api/chats", {"chat": "mychan"}, expect=400).get_json()["error"]
    assert "administratori emassiz" in client.post("/api/chats", {"chat": "@other"}, expect=400).get_json()["error"]
    client.post("/api/chats", {"chat": "@yoq_manzil"}, expect=400)
    client.post("/api/chats", {"chat": "!!!"}, expect=400)
    assert len(client.get("/api/chats").get_json()["chats"]) == 1


def test_send_test_as_quiz_polls(app, client, tg):
    client.register_login("a@x.uz")
    link_telegram(app, client)
    tg.add_chat(-100)
    chat = client.post("/api/chats", {"chat": "@mygroup"}, expect=201).get_json()["chat"]
    t = make_test(client)
    r = client.post("/api/send", {"kind": "test", "ref_id": t["id"], "chat_id": chat["id"], "send_key": "k1"},
                    expect=202).get_json()["send"]
    assert r["status"] == "done" and r["sent"] == 3 and r["failed"] == 0
    polls = [p for k, _, p in tg.sent if k == "poll"]
    assert len(polls) == 3 and polls[0]["correct"] == 1 and polls[0]["options"][1] == "Toshkent"
    # takroriy so'rov (bir xil kalit) qayta yubormaydi
    r2 = client.post("/api/send", {"kind": "test", "ref_id": t["id"], "chat_id": chat["id"], "send_key": "k1"},
                     expect=200).get_json()
    assert r2["duplicate"] and len([1 for k, *_ in tg.sent if k == "poll"]) == 3
    hist = client.get("/api/sends").get_json()["sends"]
    assert len(hist) == 1 and hist[0]["sent"] == 3
    items = client.get(f"/api/sends/{hist[0]['id']}").get_json()["items"]
    assert [i["status"] for i in items] == ["sent"] * 3


def test_send_partial_failure_and_retry(app, client, tg):
    client.register_login("a@x.uz")
    link_telegram(app, client)
    tg.add_chat(-100)
    chat = client.post("/api/chats", {"chat": "@mygroup"}, expect=201).get_json()["chat"]
    t = make_test(client)
    tg.fail_questions["2+2?"] = TelegramError("Bad Request: option too long", 400)
    s = client.post("/api/send", {"kind": "test", "ref_id": t["id"], "chat_id": chat["id"], "send_key": "k2"},
                    expect=202).get_json()["send"]
    assert (s["status"], s["sent"], s["failed"]) == ("partial", 2, 1)
    tg.fail_questions.clear()
    s = client.post(f"/api/sends/{s['id']}/retry", expect=202).get_json()["send"]
    assert (s["status"], s["sent"], s["failed"]) == ("done", 3, 0)
    assert len([1 for k, *_ in tg.sent if k == "poll"]) == 3  # takrorlanmadi


def test_send_blocked_when_invalid_or_permission_lost(app, client, tg):
    client.register_login("a@x.uz")
    link_telegram(app, client)
    tg.add_chat(-100)
    chat = client.post("/api/chats", {"chat": "@mygroup"}, expect=201).get_json()["chat"]
    bad = make_test(client, "Xato", "1. Q\nA) a\nB) b\n")  # to'g'ri javob yo'q
    assert not bad["valid"]
    r = client.post("/api/send", {"kind": "test", "ref_id": bad["id"], "chat_id": chat["id"], "send_key": "k3"}, expect=422)
    assert r.get_json()["problems"][0]["position"] == 1
    good = make_test(client)
    tg.chats[-100]["bot"]["status"] = "left"  # bot guruhdan chiqarib yuborildi
    s = client.post("/api/send", {"kind": "test", "ref_id": good["id"], "chat_id": chat["id"], "send_key": "k4"},
                    expect=202).get_json()["send"]
    assert s["status"] == "failed" and "qo'shilmagan" in s["error"]
    assert not [1 for k, *_ in tg.sent if k == "poll"]


def test_cannot_send_to_foreign_chat_or_content(app, client, make_client, tg):
    client.register_login("a@x.uz")
    link_telegram(app, client)
    tg.add_chat(-100)
    chat = client.post("/api/chats", {"chat": "@mygroup"}, expect=201).get_json()["chat"]
    t = make_test(client)
    b = make_client()
    b.register_login("b@x.uz")
    link_telegram(app, b, tg_id=2002)
    b.post("/api/send", {"kind": "test", "ref_id": t["id"], "chat_id": chat["id"], "send_key": "z"}, expect=404)


def test_poll_updates_feed_test_stats(app, client, tg):
    client.register_login("a@x.uz")
    link_telegram(app, client)
    tg.add_chat(-100)
    chat = client.post("/api/chats", {"chat": "@mygroup"}, expect=201).get_json()["chat"]
    t = make_test(client)
    client.post("/api/send", {"kind": "test", "ref_id": t["id"], "chat_id": chat["id"], "send_key": "ks"}, expect=202)
    db = DB(app.config["DB_PATH"])
    pid = db.one("SELECT poll_id FROM send_items ORDER BY position LIMIT 1")["poll_id"]
    process_update(app, db, {"update_id": 5, "poll": {"id": pid, "total_voter_count": 4,
                                                      "options": [{"voter_count": 1}, {"voter_count": 3}, {"voter_count": 0}]}})
    db.close()
    st = client.get(f"/api/tests/{t['id']}/stats", expect=200).get_json()
    q = st["sends"][0]["questions"][0]
    assert q["total"] == 4 and q["correct_percent"] == 75.0 and q["options"][1]["correct"]


# ---------------------------------------------------------------- bot auto-detect
def test_my_chat_member_autoadds_chat(app, client, tg):
    client.register_login("a@x.uz")
    link_telegram(app, client)
    tg.add_chat(-500, "channel", "Yangi kanal", "newchan", can_post=True, admins=(1001,))
    db = DB(app.config["DB_PATH"])
    process_update(app, db, {"update_id": 9, "my_chat_member": {
        "chat": {"id": -500, "type": "channel", "title": "Yangi kanal", "username": "newchan"},
        "from": {"id": 1001}, "new_chat_member": {"status": "administrator", "can_post_messages": True}}})
    chats = client.get("/api/chats").get_json()["chats"]
    assert [c["title"] for c in chats] == ["Yangi kanal"]
    process_update(app, db, {"update_id": 10, "my_chat_member": {
        "chat": {"id": -500, "type": "channel", "title": "Yangi kanal"}, "from": {"id": 1001},
        "new_chat_member": {"status": "kicked"}}})
    assert client.get("/api/chats").get_json()["chats"][0]["can_post"] is False
    db.close()


# ---------------------------------------------------------------- so'rovnomalar
SURVEY = {"title": "Bo'sh vaqt", "description": "Qiziqishlar", "anonymous": True, "delivery": "both",
          "questions": [{"text": "Nima qilasiz?", "options": ["Kitob", "Sport", "Kino"]},
                        {"text": "Qachon?", "options": ["Ertalab", "Kechqurun"]}]}


def test_survey_web_flow_and_stats(client, make_client):
    client.register_login("a@x.uz")
    s = client.post("/api/surveys", SURVEY, expect=201).get_json()["survey"]
    pub = make_client()
    d = pub.get(f"/api/public/surveys/{s['slug']}", expect=200).get_json()
    assert "user_id" not in d and len(d["questions"]) == 2
    ans = {str(q["id"]): q["options"][0]["id"] for q in d["questions"]}
    pub.post(f"/api/public/surveys/{s['slug']}/respond", {"answers": {}}, expect=422)
    pub.post(f"/api/public/surveys/{s['slug']}/respond", {"answers": ans}, expect=200)
    pub.post(f"/api/public/surveys/{s['slug']}/respond", {"answers": ans}, expect=409)  # bir martalik
    for opt in (1, 1):  # yana ikki odam
        p = make_client()
        a2 = {str(q["id"]): q["options"][opt]["id"] for q in d["questions"]}
        p.post(f"/api/public/surveys/{s['slug']}/respond", {"answers": a2}, expect=200)
    st = client.get(f"/api/surveys/{s['id']}/stats").get_json()
    assert st["total"] == 3
    q1 = st["questions"][0]
    assert [o["count"] for o in q1["options"]] == [1, 2, 0]
    assert q1["options"][1]["percent"] == 66.7 and q1["options"][1]["top"]
    client.get(f"/api/surveys/{s['id']}/responses", expect=403)  # anonim: shaxsiy javoblar yo'q
    # javob kelgach tuzilmani o'zgartirib bo'lmaydi
    changed = dict(SURVEY, questions=SURVEY["questions"][:1])
    client.put(f"/api/surveys/{s['id']}", changed, expect=409)
    client.put(f"/api/surveys/{s['id']}", dict(SURVEY, status="closed"), expect=200)
    make_client().post(f"/api/public/surveys/{s['slug']}/respond", {"answers": ans}, expect=409)


def test_survey_owner_isolation(client, make_client):
    client.register_login("a@x.uz")
    s = client.post("/api/surveys", SURVEY, expect=201).get_json()["survey"]
    b = make_client()
    b.register_login("b@x.uz")
    b.get(f"/api/surveys/{s['id']}/stats", expect=404)
    b.get(f"/api/surveys/{s['id']}", expect=404)
    b.delete(f"/api/surveys/{s['id']}", expect=404)


def test_survey_named_responses_visible_to_owner(client, make_client):
    client.register_login("a@x.uz")
    s = client.post("/api/surveys", dict(SURVEY, anonymous=False), expect=201).get_json()["survey"]
    pub = make_client()
    d = pub.get(f"/api/public/surveys/{s['slug']}").get_json()
    ans = {str(q["id"]): q["options"][0]["id"] for q in d["questions"]}
    pub.post(f"/api/public/surveys/{s['slug']}/respond", {"answers": ans}, expect=400)  # ism kerak
    pub.post(f"/api/public/surveys/{s['slug']}/respond", {"answers": ans, "name": "Vali"}, expect=200)
    rows = client.get(f"/api/surveys/{s['id']}/responses", expect=200).get_json()["responses"]
    assert rows[0]["name"] == "Vali" and rows[0]["answers"][0]["a"] == "Kitob"


def test_survey_via_bot_flow_anonymous(app, client, tg):
    client.register_login("a@x.uz")
    s = client.post("/api/surveys", SURVEY, expect=201).get_json()["survey"]
    db = DB(app.config["DB_PATH"])
    user = {"id": 777, "first_name": "Vali"}

    def say(text):
        process_update(app, db, {"update_id": 1, "message": {"chat": {"id": 777, "type": "private"}, "from": user,
                                                             "text": text}})

    def press(markup_idx):
        msg = [p for k, c, p in tg.sent if k == "msg" and p["markup"]][-1]
        data = msg["markup"]["inline_keyboard"][markup_idx][0]["callback_data"]
        process_update(app, db, {"update_id": 2, "callback_query": {"id": "c", "from": user, "data": data,
                                                                    "message": {"message_id": 5, "chat": {"id": 777}}}})
    say(f"/start sv_{s['slug']}")
    press(2)   # Kino
    press(0)   # Ertalab
    assert "Rahmat" in [p for k, c, p in tg.sent if k == "msg"][-1]["text"]
    r = db.one("SELECT * FROM survey_responses")
    assert r["telegram_id"] is None and r["respondent_name"] is None  # anonim: shaxsiy ma'lumot yo'q
    say(f"/start sv_{s['slug']}")
    assert "allaqachon" in [p for k, c, p in tg.sent if k == "msg"][-1]["text"]
    # begona odam boshqaning tugmasini bosolmaydi
    st = client.get(f"/api/surveys/{s['id']}/stats").get_json()
    assert st["total"] == 1 and st["by_source"] == {"bot": 1}
    db.close()


def test_bot_callback_wrong_user_rejected(app, client, tg):
    client.register_login("a@x.uz")
    s = client.post("/api/surveys", dict(SURVEY, anonymous=False), expect=201).get_json()["survey"]
    db = DB(app.config["DB_PATH"])
    process_update(app, db, {"update_id": 1, "message": {"chat": {"id": 777, "type": "private"},
                                                         "from": {"id": 777, "first_name": "V"},
                                                         "text": f"/start sv_{s['slug']}"}})
    msg = [p for k, c, p in tg.sent if k == "msg" and p["markup"]][-1]
    data = msg["markup"]["inline_keyboard"][0][0]["callback_data"]
    process_update(app, db, {"update_id": 2, "callback_query": {"id": "c", "from": {"id": 888}, "data": data,
                                                                "message": {"message_id": 5, "chat": {"id": 888}}}})
    assert db.one("SELECT COUNT(*) c FROM survey_answers")["c"] == 0
    db.close()


def test_send_survey_to_chat_has_buttons(app, client, tg):
    client.register_login("a@x.uz")
    link_telegram(app, client)
    tg.add_chat(-100)
    chat = client.post("/api/chats", {"chat": "@mygroup"}, expect=201).get_json()["chat"]
    s = client.post("/api/surveys", SURVEY, expect=201).get_json()["survey"]
    r = client.post("/api/send", {"kind": "survey", "ref_id": s["id"], "chat_id": chat["id"], "send_key": "sv1"},
                    expect=202).get_json()["send"]
    assert r["status"] == "done"
    kb = [p for k, c, p in tg.sent if k == "msg"][-1]["markup"]["inline_keyboard"]
    urls = [b[0]["url"] for b in kb]
    assert any("t.me/testify_bot?start=sv_" + s["slug"] in u for u in urls) and any(f"/s/{s['slug']}" in u for u in urls)


# ---------------------------------------------------------------- admin
def test_admin_panel(app, client, make_client):
    admin = make_client()
    admin.register_login("admin@example.com", name="Admin")
    client.register_login("u@x.uz")
    st = admin.get("/api/admin/stats", expect=200).get_json()
    assert st["users"] == 2
    users = admin.get("/api/admin/users?q=u@x", expect=200).get_json()["users"]
    uid = users[0]["id"]
    admin.patch(f"/api/admin/users/{uid}", {"is_active": False}, expect=200)
    client.get("/api/tests", expect=401)  # bloklangan foydalanuvchi sessiyasi tugaydi
    client.post("/api/auth/login", {"email": "u@x.uz", "password": "parol1234"}, expect=403)
    assert admin.get("/api/admin/log").get_json()["log"][0]["action"] == "bloklash"
    me = admin.get("/api/auth/me").get_json()["user"]
    admin.patch(f"/api/admin/users/{me['id']}", {"is_active": False}, expect=400)
    admin.get("/api/admin/bot", expect=200)
    admin.get("/api/admin/sends", expect=200)
    admin.get("/api/admin/errors", expect=200)


def test_public_pages_and_headers(client):
    r = client.get("/")
    assert r.status_code == 200 and "Content-Security-Policy" in r.headers
    assert client.get("/api/yo'q", expect=404).get_json()["error"]
