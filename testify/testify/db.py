"""SQLite qatlami: ulanish, sxema va kichik yordamchilar."""
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user','admin')),
  is_active INTEGER NOT NULL DEFAULT 1,
  email_verified INTEGER NOT NULL DEFAULT 0,
  session_version INTEGER NOT NULL DEFAULT 1,
  telegram_id INTEGER,
  telegram_username TEXT,
  telegram_name TEXT,
  telegram_linked_at TEXT,
  created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_users_telegram ON users(telegram_id) WHERE telegram_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,              -- verify | reset | tglink
  token_hash TEXT NOT NULL UNIQUE,
  expires_at TEXT NOT NULL,
  used_at TEXT
);

CREATE TABLE IF NOT EXISTS tests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS questions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  test_id INTEGER NOT NULL REFERENCES tests(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  text TEXT NOT NULL,
  explanation TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS answers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  text TEXT NOT NULL,
  is_correct INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS telegram_chats (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  chat_id INTEGER NOT NULL,
  title TEXT NOT NULL,
  username TEXT,
  chat_type TEXT NOT NULL,
  can_post INTEGER NOT NULL DEFAULT 1,
  note TEXT,
  created_at TEXT NOT NULL,
  UNIQUE (user_id, chat_id)
);

CREATE TABLE IF NOT EXISTS surveys (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  slug TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  anonymous INTEGER NOT NULL DEFAULT 1,
  allow_multiple INTEGER NOT NULL DEFAULT 0,
  delivery TEXT NOT NULL DEFAULT 'both' CHECK (delivery IN ('bot','link','both')),
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS survey_questions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  survey_id INTEGER NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS survey_options (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  question_id INTEGER NOT NULL REFERENCES survey_questions(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS survey_responses (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  survey_id INTEGER NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
  respondent_key TEXT NOT NULL,     -- bir martalik javobni tekshirish uchun qaytarilmas xesh
  telegram_id INTEGER,              -- faqat anonim bo'lmagan so'rovnomalarda
  respondent_name TEXT,             -- faqat anonim bo'lmagan so'rovnomalarda
  source TEXT NOT NULL,             -- bot | web
  status TEXT NOT NULL DEFAULT 'in_progress',
  created_at TEXT NOT NULL,
  completed_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_resp_survey ON survey_responses(survey_id, respondent_key);
CREATE TABLE IF NOT EXISTS survey_answers (
  response_id INTEGER NOT NULL REFERENCES survey_responses(id) ON DELETE CASCADE,
  question_id INTEGER NOT NULL REFERENCES survey_questions(id) ON DELETE CASCADE,
  option_id INTEGER NOT NULL REFERENCES survey_options(id) ON DELETE CASCADE,
  PRIMARY KEY (response_id, question_id)
);

CREATE TABLE IF NOT EXISTS send_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  send_key TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('test','survey')),
  ref_id INTEGER NOT NULL,
  title TEXT NOT NULL,
  chat_id INTEGER NOT NULL,
  chat_title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',  -- queued | running | done | partial | failed
  total INTEGER NOT NULL DEFAULT 0,
  sent INTEGER NOT NULL DEFAULT 0,
  failed INTEGER NOT NULL DEFAULT 0,
  error TEXT,
  created_at TEXT NOT NULL,
  finished_at TEXT,
  UNIQUE (user_id, send_key)
);
CREATE TABLE IF NOT EXISTS send_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  send_id INTEGER NOT NULL REFERENCES send_history(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  question_id INTEGER REFERENCES questions(id) ON DELETE SET NULL,
  label TEXT NOT NULL,
  payload TEXT NOT NULL,            -- yuboriladigan kontentning JSON surati
  status TEXT NOT NULL DEFAULT 'pending',  -- pending | sent | failed
  error TEXT,
  message_id INTEGER,
  poll_id TEXT,
  option_counts TEXT,               -- Telegram poll yangilanishlaridan: JSON ro'yxat
  voter_total INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_items_poll ON send_items(poll_id);

CREATE TABLE IF NOT EXISTS known_chats (
  chat_id INTEGER PRIMARY KEY,
  title TEXT,
  username TEXT,
  chat_type TEXT,
  bot_status TEXT,
  can_post INTEGER NOT NULL DEFAULT 0,
  added_by_tg_id INTEGER,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS error_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL,
  message TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS admin_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  admin_id INTEGER NOT NULL,
  action TEXT NOT NULL,
  target TEXT,
  created_at TEXT NOT NULL
);
"""


def now(delta_seconds=0):
    return (datetime.now(timezone.utc) + timedelta(seconds=delta_seconds)).strftime("%Y-%m-%d %H:%M:%S")


class DB:
    def __init__(self, path):
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.conn = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")

    def one(self, sql, args=()):
        return self.conn.execute(sql, args).fetchone()

    def all(self, sql, args=()):
        return self.conn.execute(sql, args).fetchall()

    def run(self, sql, args=()):
        return self.conn.execute(sql, args).lastrowid

    def exec(self, sql, args=()):
        return self.conn.execute(sql, args).rowcount

    @contextmanager
    def tx(self):
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")

    def close(self):
        self.conn.close()


def open_db(path):
    db = DB(path)
    db.conn.executescript(SCHEMA)
    return db


def get_db():
    if "db" not in g:
        g.db = DB(current_app.config["DB_PATH"])
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def log_error(db, source, message):
    try:
        db.run("INSERT INTO error_log(source,message,created_at) VALUES (?,?,?)",
               (source, str(message)[:1000], now()))
    except Exception:  # jurnal yozilmasa asosiy ish to'xtamasin
        pass
