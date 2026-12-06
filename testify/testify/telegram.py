"""Telegram Bot API mijozi. Bot tokeni faqat shu yerda (serverda) ishlatiladi."""
import requests

API = "https://api.telegram.org"


class TelegramError(Exception):
    def __init__(self, description, code=None, retry_after=None):
        super().__init__(description)
        self.description = description
        self.code = code
        self.retry_after = retry_after


def friendly(err):
    """Telegram xatosini foydalanuvchiga tushunarli xabarga aylantiradi."""
    d = (getattr(err, "description", None) or str(err)).lower()
    if "chat not found" in d:
        return "Guruh/kanal topilmadi. Bot unga qo'shilganini tekshiring."
    if "not enough rights" in d or "need administrator rights" in d or "have no rights" in d \
            or "can't post" in d or "forbidden" in d:
        return "Botda yuborish huquqi yo'q. Botni guruh/kanalga qo'shib, administrator (post yuborish) huquqini bering."
    if "bot was kicked" in d or "bot is not a member" in d or "bot was blocked" in d:
        return "Bot guruh/kanaldan olib tashlangan. Uni qayta qo'shing."
    if "too many requests" in d:
        return "Telegram so'rovlar chegarasi oshdi. Birozdan so'ng qayta urinib ko'ring."
    if "bot sozlanmagan" in d:
        return "Telegram bot serverda sozlanmagan (BOT_TOKEN)."
    if "question is too long" in d or "option" in d and "too long" in d:
        return "Savol yoki variant matni Telegram chegarasidan uzun."
    return f"Telegram xatosi: {err}"


class TelegramClient:
    def __init__(self, token):
        self.token = token or ""
        self.http = requests.Session()

    @property
    def configured(self):
        return bool(self.token)

    def call(self, method, timeout=20, **params):
        if not self.token:
            raise TelegramError("Bot sozlanmagan")
        try:
            r = self.http.post(f"{API}/bot{self.token}/{method}", json=params, timeout=timeout)
            data = r.json()
        except requests.RequestException as e:
            raise TelegramError(f"Telegramga ulanib bo'lmadi: {e.__class__.__name__}") from None
        except ValueError:
            raise TelegramError("Telegramdan noto'g'ri javob keldi", r.status_code) from None
        if not data.get("ok"):
            ra = (data.get("parameters") or {}).get("retry_after")
            raise TelegramError(data.get("description", "Noma'lum xato"), data.get("error_code"), ra)
        return data["result"]

    # -- qulaylik metodlari
    def get_me(self):
        return self.call("getMe")

    def get_chat(self, chat):
        return self.call("getChat", chat_id=chat)

    def get_chat_member(self, chat, user_id):
        return self.call("getChatMember", chat_id=chat, user_id=user_id)

    def send_poll_quiz(self, chat_id, question, options, correct_idx, explanation=""):
        p = dict(chat_id=chat_id, question=question, options=options, type="quiz",
                 correct_option_id=correct_idx, is_anonymous=True)
        if explanation:
            p["explanation"] = explanation
        return self.call("sendPoll", **p)

    def send_message(self, chat_id, text, reply_markup=None, **kw):
        p = dict(chat_id=chat_id, text=text, disable_web_page_preview=True, **kw)
        if reply_markup:
            p["reply_markup"] = reply_markup
        return self.call("sendMessage", **p)

    def edit_message_text(self, chat_id, message_id, text):
        return self.call("editMessageText", chat_id=chat_id, message_id=message_id, text=text)

    def answer_callback(self, cb_id, text=""):
        return self.call("answerCallbackQuery", callback_query_id=cb_id, text=text)

    def get_updates(self, offset, timeout=25):
        if not self.token:
            raise TelegramError("Bot sozlanmagan")
        try:
            r = self.http.post(f"{API}/bot{self.token}/getUpdates", timeout=timeout + 10, json={
                "offset": offset, "timeout": timeout,
                "allowed_updates": ["message", "callback_query", "my_chat_member", "poll"]})
            data = r.json()
        except (requests.RequestException, ValueError) as e:
            raise TelegramError(f"getUpdates: {e.__class__.__name__}") from None
        if not data.get("ok"):
            raise TelegramError(data.get("description", "getUpdates xatosi"), data.get("error_code"))
        return data["result"]


# ---- manzilni tekshirish ----------------------------------------------------
def check_chat_access(tg, chat_ref, user_tg_id):
    """Bot manzilga yubora oladimi va foydalanuvchi uning administratorimi — tekshiradi.

    Muvaffaqiyatda: {chat_id, title, username, chat_type}. Aks holda TelegramError(tushunarli xabar).
    """
    chat = tg.get_chat(chat_ref)
    ctype = chat.get("type")
    if ctype == "private":
        raise TelegramError("Shaxsiy chatga yuborish qo'llab-quvvatlanmaydi; guruh yoki kanal tanlang.")
    me = tg.get_me()
    bm = tg.get_chat_member(chat["id"], me["id"])
    st = bm.get("status")
    if st in ("left", "kicked"):
        raise TelegramError("Bot bu guruh/kanalga qo'shilmagan yoki olib tashlangan.")
    if ctype == "channel":
        if st != "creator" and not (st == "administrator" and bm.get("can_post_messages", False)):
            raise TelegramError("Botga kanalda post yuborish huquqi berilmagan (administrator qiling).")
    else:
        if st == "restricted" and not bm.get("can_send_polls", False):
            raise TelegramError("Botga bu guruhda so'rov yuborish cheklangan.")
    um = tg.get_chat_member(chat["id"], user_tg_id)
    if um.get("status") not in ("creator", "administrator"):
        raise TelegramError("Siz bu guruh/kanalning administratori emassiz, shu sabab uni ulab bo'lmaydi.")
    return {"chat_id": chat["id"], "title": chat.get("title") or chat.get("username") or str(chat["id"]),
            "username": chat.get("username"), "chat_type": ctype}
