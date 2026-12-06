import itertools
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from testify import create_app  # noqa: E402
from testify.telegram import TelegramError  # noqa: E402


class FakeTG:
    """Telegram Bot API o'rniga ishlatiladigan soxta mijoz."""
    configured = True

    def __init__(self):
        self.sent = []          # (method, chat_id, payload)
        self.fail_questions = {}  # savol matni -> TelegramError
        self.chats = {}         # chat_id -> {"type","title","username","bot":{status,...},"admins":{user_id:status}}
        self.ids = itertools.count(100)
        self.me = {"id": 999, "username": "testify_bot", "first_name": "Testify"}

    def add_chat(self, chat_id, ctype="supergroup", title="Guruh", username="mygroup", bot_status="administrator",
                 can_post=True, admins=(1001,)):
        self.chats[chat_id] = {"type": ctype, "title": title, "username": username,
                               "bot": {"status": bot_status, "can_post_messages": can_post},
                               "admins": {a: "administrator" for a in admins}}

    def _chat(self, ref):
        for cid, c in self.chats.items():
            if ref == cid or ref == "@" + (c["username"] or "~"):
                return cid, c
        raise TelegramError("Bad Request: chat not found", 400)

    def get_me(self):
        return self.me

    def get_chat(self, ref):
        cid, c = self._chat(ref)
        return {"id": cid, "type": c["type"], "title": c["title"], "username": c["username"]}

    def get_chat_member(self, ref, uid):
        cid, c = self._chat(ref)
        if uid == self.me["id"]:
            return dict(c["bot"])
        return {"status": c["admins"].get(uid, "member")}

    def send_poll_quiz(self, chat_id, question, options, correct_idx, explanation=""):
        if question in self.fail_questions:
            raise self.fail_questions[question]
        mid = next(self.ids)
        self.sent.append(("poll", chat_id, {"question": question, "options": options, "correct": correct_idx,
                                            "explanation": explanation}))
        return {"message_id": mid, "poll": {"id": f"poll{mid}"}}

    def send_message(self, chat_id, text, reply_markup=None, **kw):
        mid = next(self.ids)
        self.sent.append(("msg", chat_id, {"text": text, "markup": reply_markup}))
        return {"message_id": mid}

    def edit_message_text(self, chat_id, message_id, text):
        self.sent.append(("edit", chat_id, {"text": text}))

    def answer_callback(self, cb_id, text=""):
        self.sent.append(("cb", None, {"text": text}))

    def call(self, method, **kw):
        return True


@pytest.fixture()
def tg():
    return FakeTG()


@pytest.fixture()
def app(tmp_path, tg):
    a = create_app({"TESTING": True, "SECRET_KEY": "test-secret", "DB_PATH": str(tmp_path / "t.db"),
                    "TG_CLIENT": tg, "SEND_SYNC": True, "SEND_DELAY": 0, "DEV_MODE": True,
                    "TESTING_NO_LIMIT": True, "BOT_USERNAME": "testify_bot",
                    "ADMIN_EMAIL": "admin@example.com"})
    return a


class Client:
    def __init__(self, app):
        self.c = app.test_client()
        self.csrf = None

    def req(self, method, url, json=None, expect=None):
        h = {"X-CSRF-Token": self.csrf} if self.csrf else {}
        r = getattr(self.c, method)(url, json=json, headers=h)
        if expect is not None:
            assert r.status_code == expect, (r.status_code, r.get_json())
        return r

    def get(self, url, **k): return self.req("get", url, **k)
    def post(self, url, json=None, **k): return self.req("post", url, json, **k)
    def put(self, url, json=None, **k): return self.req("put", url, json, **k)
    def patch(self, url, json=None, **k): return self.req("patch", url, json, **k)
    def delete(self, url, **k): return self.req("delete", url, **k)

    def register_login(self, email="user@example.com", name="Ali", pw="parol1234"):
        r = self.post("/api/auth/register", {"name": name, "email": email, "password": pw}, expect=200)
        link = r.get_json()["dev_link"]
        self.post("/api/auth/verify", {"token": link.split("token=")[1]}, expect=200)
        r = self.post("/api/auth/login", {"email": email, "password": pw}, expect=200)
        self.csrf = r.get_json()["csrf"]
        return r.get_json()["user"]


@pytest.fixture()
def client(app):
    return Client(app)


@pytest.fixture()
def make_client(app):
    return lambda: Client(app)
