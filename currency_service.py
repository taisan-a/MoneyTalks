"""Currency conversion service for Money Talks AI.

All amounts are stored in the database in KZT.
This module only converts values for display and converts user input back to KZT.
Exchange rates are refreshed from ExchangeRate-API and cached locally.
"""
import json
import urllib.request
from pathlib import Path

CURRENCY_SYMBOLS = {"KZT": "₸", "USD": "$", "RUB": "₽"}
CURRENCY_RATES = {"KZT": 1.0, "USD": 1.0 / 470.0, "RUB": 1.0 / 5.2}
CURRENCY_RATE_DATE = "резервный курс"
CURRENCY_CODE = "KZT"

DATA_DIR = Path(__file__).resolve().parent / "data"
DATA_DIR.mkdir(exist_ok=True)
CACHE_FILE = DATA_DIR / "currency_rates.json"


def set_currency_code(code):
    """Set the currency used by money() for display."""
    global CURRENCY_CODE
    if code not in CURRENCY_SYMBOLS:
        code = "KZT"
    CURRENCY_CODE = code


def convert_from_kzt(value, code=None):
    """Convert a stored KZT amount to the selected display currency."""
    code = code or CURRENCY_CODE
    return float(value or 0) * float(CURRENCY_RATES.get(code, 1.0))


def convert_to_kzt(value, code=None):
    """Convert an entered display-currency amount back to KZT for storage."""
    code = code or CURRENCY_CODE
    rate = float(CURRENCY_RATES.get(code, 1.0))
    return float(value or 0) / rate if rate else float(value or 0)


def money(value):
    """Format a stored KZT amount in the currently selected currency."""
    shown = convert_from_kzt(value)
    symbol = CURRENCY_SYMBOLS.get(CURRENCY_CODE, "₸")
    decimals = 2 if CURRENCY_CODE == "USD" else 0
    return f"{shown:,.{decimals}f} {symbol}".replace(",", " ")


def load_currency_rates(timeout=4):
    """Refresh KZT rates; use the cached rates when offline."""
    global CURRENCY_RATES, CURRENCY_RATE_DATE
    try:
        request = urllib.request.Request(
            "https://open.er-api.com/v6/latest/KZT",
            headers={"User-Agent": "MoneyTalksAI/1.0"}
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))

        if payload.get("result") != "success" or payload.get("base_code") != "KZT":
            raise ValueError("Invalid exchange-rate response")

        rates = payload.get("rates", {})
        fresh = {
            "KZT": 1.0,
            "USD": float(rates["USD"]),
            "RUB": float(rates["RUB"])
        }
        if min(fresh.values()) <= 0:
            raise ValueError("Invalid exchange rates")

        CURRENCY_RATES = fresh
        CURRENCY_RATE_DATE = payload.get("time_last_update_utc", "сегодня")
        CACHE_FILE.write_text(
            json.dumps(
                {"rates": CURRENCY_RATES, "updated": CURRENCY_RATE_DATE},
                ensure_ascii=False
            ),
            encoding="utf-8"
        )
        return True
    except Exception:
        try:
            saved = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            rates = saved.get("rates", {})
            if all(float(rates.get(code, 0)) > 0 for code in ("KZT", "USD", "RUB")):
                CURRENCY_RATES = {code: float(rates[code]) for code in ("KZT", "USD", "RUB")}
                CURRENCY_RATE_DATE = saved.get("updated", "сохранённый курс")
        except Exception:
            pass
        return False
