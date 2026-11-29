import pytest

from app.config import DEFAULT_LOG_LEVEL, parse_log_level


@pytest.mark.parametrize("value", ["DEBUG", "debug", " warning ", "Error", "CRITICAL"])
def test_valid_levels_are_normalised(value: str) -> None:
    assert parse_log_level(value) == value.strip().upper()


@pytest.mark.parametrize("value", [None, "", "   ", "verbose", "INFOO"])
def test_missing_or_unknown_level_falls_back_to_default(value: str | None) -> None:
    assert parse_log_level(value) == DEFAULT_LOG_LEVEL == "INFO"
