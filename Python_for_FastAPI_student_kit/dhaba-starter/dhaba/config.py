"""All settings in one place. Values come from .env."""
import math
import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

from dhaba.errors import ConfigurationError

load_dotenv()


def _file_setting(name: str, default: str) -> str:
    value = os.getenv(name, default)
    path = Path(value)
    if not value.strip() or path.is_dir() or not path.parent.is_dir():
        raise ConfigurationError(f"{name} must name a file in an existing directory")
    return value


DB_PATH: str = _file_setting("DB_PATH", "dhaba.db")
LOG_FILE: str = _file_setting("LOG_FILE", "dhaba.log")
WEATHER_URL: str = os.getenv(
    "WEATHER_URL", "https://api.open-meteo.com/v1/forecast"
)
try:
    endpoint = urlsplit(WEATHER_URL)
    if (
        endpoint.scheme not in {"http", "https"}
        or not endpoint.hostname
        or endpoint.port == 0
        or any(c.isspace() for c in WEATHER_URL)
    ):
        raise ValueError
except ValueError:
    raise ConfigurationError("WEATHER_URL must be a valid HTTP or HTTPS URL") from None

try:
    STOVES: int = int(os.getenv("STOVES", "2"))
    if STOVES < 1:
        raise ValueError
except ValueError:
    raise ConfigurationError("STOVES must be a positive integer") from None

try:
    PAYMENT_TIMEOUT: float = float(os.getenv("PAYMENT_TIMEOUT", "2"))
    if not math.isfinite(PAYMENT_TIMEOUT) or PAYMENT_TIMEOUT <= 0:
        raise ValueError
except ValueError:
    raise ConfigurationError("PAYMENT_TIMEOUT must be a finite positive number") from None
