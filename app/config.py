"""Runtime configuration read from environment variables (.env in local dev)."""

import logging
import os

from dotenv import load_dotenv

DEFAULT_LOG_LEVEL = "INFO"
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


def parse_log_level(value: str | None) -> str:
    """'debug ' -> 'DEBUG'; missing or unknown value -> DEFAULT_LOG_LEVEL."""
    level = (value or "").strip().upper()
    return level if level in LOG_LEVELS else DEFAULT_LOG_LEVEL


def configure_logging() -> None:
    """Set the log level from LOG_LEVEL; an invalid value falls back to INFO with a warning."""
    load_dotenv()
    raw = os.getenv("LOG_LEVEL")
    level = parse_log_level(raw)
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if raw and raw.strip().upper() != level:
        logging.getLogger(__name__).warning("LOG_LEVEL=%r invalide, niveau %s utilisé", raw, level)
