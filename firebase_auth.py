"""Firebase Authentication REST client for Money Talks AI desktop."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from config_loader import load_env


class FirebaseAuthError(RuntimeError):
    pass


class FirebaseAuth:
    BASE = "https://identitytoolkit.googleapis.com/v1"

    def __init__(self):
        load_env()
        self.api_key = os.getenv("FIREBASE_API_KEY", "").strip()
        self.project_id = os.getenv("FIREBASE_PROJECT_ID", "").strip()

    @property
    def configured(self):
        return bool(self.api_key and self.project_id)

    def _post(self, endpoint, payload):
        if not self.configured:
            raise FirebaseAuthError(
                "Firebase не настроен. Проверьте FIREBASE_API_KEY и FIREBASE_PROJECT_ID в .env."
            )
        url = f"{self.BASE}/{endpoint}?key={urllib.parse.quote(self.api_key)}"
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            try:
                detail = json.loads(error.read().decode("utf-8"))
                message = detail.get("error", {}).get("message", "UNKNOWN_ERROR")
            except Exception:
                message = "HTTP_ERROR"
            messages = {
                "EMAIL_EXISTS": "Аккаунт с такой почтой уже существует.",
                "EMAIL_NOT_FOUND": "Аккаунт с такой почтой не найден.",
                "INVALID_PASSWORD": "Неверный пароль.",
                "INVALID_LOGIN_CREDENTIALS": "Неверная почта или пароль.",
                "WEAK_PASSWORD : Password should be at least 6 characters": "Пароль слишком короткий.",
                "USER_DISABLED": "Этот аккаунт отключён.",
                "INVALID_EMAIL": "Проверьте адрес электронной почты.",
                "TOO_MANY_ATTEMPTS_TRY_LATER": "Слишком много попыток. Попробуйте позже.",
                "OPERATION_NOT_ALLOWED": "В Firebase не включён вход по Email/Password.",
                "API_KEY_INVALID": "Firebase API key указан неверно.",
            }
            raise FirebaseAuthError(messages.get(message, "Firebase Authentication: " + message)) from None
        except urllib.error.URLError as error:
            raise FirebaseAuthError("Не удалось подключиться к Firebase: " + str(error.reason)) from None

    def register(self, email, password):
        return self._post("accounts:signUp", {
            "email": email.strip().lower(),
            "password": password,
            "returnSecureToken": True,
        })

    def login(self, email, password):
        return self._post("accounts:signInWithPassword", {
            "email": email.strip().lower(),
            "password": password,
            "returnSecureToken": True,
        })

    def send_password_reset(self, email):
        return self._post("accounts:sendOobCode", {
            "requestType": "PASSWORD_RESET",
            "email": email.strip().lower(),
        })
