"""Run this file to test Gemini and Gmail authentication."""
from ai_assistant import GeminiAssistant
from email_service import GmailMailer


def test_gemini():
    print("\n[1/2] Проверяем Gemini...")
    assistant = GeminiAssistant()
    answer = assistant.ask("Ответь одним коротким предложением: подключение работает?")
    print("Gemini ответил:", answer)


def test_gmail():
    print("\n[2/2] Проверяем вход в Gmail SMTP...")
    mailer = GmailMailer()
    if not mailer.user or not mailer.password:
        raise RuntimeError("Заполните SMTP_USER и SMTP_PASSWORD в .env.")
    import ssl
    import smtplib
    with smtplib.SMTP(mailer.host, mailer.port, timeout=25) as server:
        server.ehlo()
        server.starttls(context=ssl.create_default_context())
        server.ehlo()
        server.login(mailer.user, mailer.password)
    print("Gmail SMTP: вход выполнен успешно. Тестовое письмо не отправлялось.")


if __name__ == "__main__":
    for test in (test_gemini, test_gmail):
        try:
            test()
        except Exception as error:
            print("ОШИБКА:", error)
    print("\nПроверка завершена.")
