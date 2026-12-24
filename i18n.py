"""Language resource loader for Money Talks AI.

Use: from i18n import Translator; translator = Translator(APP_DIR); translator.set_language("en"); translator.tr("nav.home")
Language files live in ./languages and can be edited without changing main.py.
"""
import json
from pathlib import Path

class Translator:
    def __init__(self, app_dir, language="ru"):
        self.languages_dir = Path(app_dir) / "languages"
        self.language = "ru"
        self.catalog = {}
        self.set_language(language)

    def set_language(self, language):
        code = language if language in ("ru", "en") else "ru"
        path = self.languages_dir / f"{code}.json"
        try:
            self.catalog = json.loads(path.read_text(encoding="utf-8"))
            self.language = code
        except (OSError, json.JSONDecodeError):
            if code != "ru":
                self.set_language("ru")
            else:
                self.catalog = {}
                self.language = "ru"
        return self.language

    def tr(self, key, **values):
        value = self.catalog.get(key, key)
        try:
            return value.format(**values)
        except (KeyError, ValueError):
            return value
