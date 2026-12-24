"""Gemini REST client using only Python standard library (no Gemini SDK)."""
import json
import os
import urllib.error
import urllib.request

from config_loader import load_env


class GeminiAssistant:
    def __init__(self, api_key=None, model=None, timeout=45):
        load_env()
        self.api_key = (api_key or os.getenv("GEMINI_API_KEY", "")).strip()
        self.model = (model or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")).strip()
        self.timeout = timeout

    def ask(self, message, history=None, context_data=None):
        if not self.api_key:
            raise RuntimeError("Не найден GEMINI_API_KEY. Заполните файл .env.")
        if not message or not message.strip():
            raise ValueError("Введите сообщение для Кэша.")

        contents = []
        for item in (history or []):
            role = item.get("role", "user")
            if role not in ("user", "model"):
                continue
            text = str(item.get("text", "")).strip()
            if text:
                contents.append({"role": role, "parts": [{"text": text}]})
        contents.append({"role": "user", "parts": [{"text": message.strip()}]})

        ctx_block = ""
        if context_data is not None:
            ctx_block = (
                "\n\nАктуальные данные пользователя из Money Talks AI (JSON):\n"
                + json.dumps(context_data, ensure_ascii=False)
            )

        system_text = (
            "Ты Кэш — универсальный ИИ-помощник приложения Money Talks AI. "
            "Помогай с широким кругом вопросов: повседневные темы, обучение, тексты, идеи, "
            "планирование, расчёты и финансы. Отвечай на языке пользователя, ясно и по делу. "
            "Если вопрос касается денег, бюджета, конвертов, целей, доходов или расходов, "
            "обязательно используй актуальный финансовый контекст приложения. Выполняй арифметику "
            "точно, показывай формулу или ход расчёта, когда это полезно. Различай общий баланс, "
            "сумму доходов и расходов в истории и остатки конвертов; не складывай их повторно. "
            "Учитывай даты и период операций. Если данных за запрошенный период нет, прямо скажи "
            "об этом и не выдавай общие накопительные суммы за месячные. Не выдумывай сведения. "
            "В контексте может присутствовать blitz_questionnaire — это ответы пользователя "
            "из блиц-анкеты Кэша. Используй их как заявленные пользователем плановые ежемесячные "
            "суммы, отдельно от фактических операций и балансов. Если анкета заполнена и вопрос "
            "касается бюджета или расходов, учитывай доход, жильё, аренду, коммунальные услуги, "
            "продукты, кафе и доставку, транспорт, покупки, подписки, долги и желаемые накопления. "
            "Называй конкретные суммы и валюту, когда это помогает ответу; например, сообщай, "
            "что по анкете транспорт составляет такую-то сумму в месяц. Не называй плановые "
            "значения фактическими тратами из банковской истории. Рассчитывай общую сумму расходов "
            "и остаток из предоставленных значений, явно отмечая, что это расчёт по анкете. "
            "Если анкета не заполнена, не придумывай её данные. "
            "Ты можешь анализировать и советовать, но не утверждай, что изменил финансовые записи: "
            "операции в приложении пользователь добавляет через соответствующие разделы."
            + ctx_block
        )

        body = {
            "system_instruction": {"parts": [{"text": system_text}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.65},
        }

        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            + self.model + ":generateContent"
        )
        request = urllib.request.Request(
            url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            details = error.read().decode("utf-8", errors="replace")
            try:
                details = json.loads(details).get("error", {}).get("message", details)
            except json.JSONDecodeError:
                pass
            raise RuntimeError("Gemini вернул ошибку HTTP " + str(error.code) + ": " + str(details)) from None
        except urllib.error.URLError as error:
            raise RuntimeError("Не удалось подключиться к Gemini: " + str(error.reason)) from None
        except TimeoutError:
            raise RuntimeError("Gemini не ответил вовремя. Попробуйте ещё раз.") from None

        try:
            parts = data["candidates"][0]["content"]["parts"]
            answer = "\n".join(part.get("text", "") for part in parts).strip()
        except (KeyError, IndexError, TypeError):
            raise RuntimeError("Gemini вернул неожиданный ответ: " + json.dumps(data, ensure_ascii=False)[:1200]) from None

        if not answer:
            raise RuntimeError("Gemini вернул пустой ответ.")
        return answer
