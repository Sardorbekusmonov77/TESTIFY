"""Email yuborish. SMTP sozlanmagan bo'lsa xat jurnalga yoziladi (faqat ishlab chiqish uchun)."""
import smtplib
import threading
from email.message import EmailMessage

from flask import current_app


def send_mail(to, subject, body):
    cfg = current_app.config
    app = current_app._get_current_object()
    if not cfg.get("SMTP_HOST"):
        app.logger.warning("SMTP sozlanmagan. Xat: to=%s subject=%s\n%s", to, subject, body)
        app.config.setdefault("_OUTBOX", []).append({"to": to, "subject": subject, "body": body})
        del app.config["_OUTBOX"][:-50]
        return False

    def _send():
        try:
            msg = EmailMessage()
            msg["From"] = cfg["MAIL_FROM"]
            msg["To"] = to
            msg["Subject"] = subject
            msg.set_content(body)
            port = int(cfg["SMTP_PORT"])
            if port == 465:
                s = smtplib.SMTP_SSL(cfg["SMTP_HOST"], port, timeout=20)
            else:
                s = smtplib.SMTP(cfg["SMTP_HOST"], port, timeout=20)
                s.starttls()
            if cfg.get("SMTP_USER"):
                s.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"])
            s.send_message(msg)
            s.quit()
        except Exception as e:  # noqa: BLE001
            app.logger.error("Email yuborilmadi: %s", e)

    threading.Thread(target=_send, daemon=True).start()
    return True
