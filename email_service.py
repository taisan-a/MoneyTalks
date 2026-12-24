"""Gmail SMTP sender using only Python standard library."""
import os
import smtplib
import ssl
from email.message import EmailMessage

from config_loader import load_env


class GmailMailer:
    def __init__(self):
        load_env()
        self.host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
        self.port = int(os.getenv("SMTP_PORT", "587"))
        self.user = os.getenv("SMTP_USER", os.getenv("SMTP_EMAIL", "")).strip()
        self.password = os.getenv("SMTP_PASSWORD", "").replace(" ", "").strip()
        self.sender = os.getenv("SMTP_FROM", self.user).strip()

    def send_email(self, recipient, subject, body):
        if not self.user or not self.password:
            raise RuntimeError("Заполните SMTP_USER и SMTP_PASSWORD в .env.")
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)

        context = ssl.create_default_context()
        try:
            with smtplib.SMTP(self.host, self.port, timeout=25) as server:
                server.ehlo()
                server.starttls(context=context)
                server.ehlo()
                server.login(self.user, self.password)
                server.send_message(message)
        except smtplib.SMTPAuthenticationError:
            raise RuntimeError(
                "Gmail не принял пароль. Нужен пароль приложения Google, "
                "а не обычный пароль от Gmail."
            ) from None
        except (smtplib.SMTPException, OSError) as error:
            raise RuntimeError("Ошибка отправки через Gmail: " + str(error)) from None
