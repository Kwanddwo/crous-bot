import pytest

from crous_bot.config import ConfigError, load_settings

from .conftest import SEARCH_URL

ENV_VARS = (
    "CROUS_SEARCH_URLS",
    "CHECK_INTERVAL_MINUTES",
    "SMTP_USER",
    "SMTP_PASSWORD",
    "MAIL_TO",
    "MAIL_FROM",
    "SMTP_HOST",
    "SMTP_PORT",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def test_reads_lists_separated_by_commas_or_spaces(monkeypatch):
    other = SEARCH_URL.replace("Bourges", "Blois")
    monkeypatch.setenv("CROUS_SEARCH_URLS", f"{SEARCH_URL}, {other}")
    monkeypatch.setenv("MAIL_TO", "a@example.com b@example.com")
    monkeypatch.setenv("SMTP_USER", "bot@example.com")
    s = load_settings(env_file=None)
    assert s.search_urls == [SEARCH_URL, other]
    assert s.mail_to == ["a@example.com", "b@example.com"]
    assert s.mail_from == "bot@example.com"


def test_missing_urls_is_a_clear_error():
    with pytest.raises(ConfigError, match="CROUS_SEARCH_URLS"):
        load_settings(env_file=None)


def test_rejects_non_crous_url(monkeypatch):
    monkeypatch.setenv("CROUS_SEARCH_URLS", "https://example.com/search")
    with pytest.raises(ConfigError, match="Not a CROUS"):
        load_settings(env_file=None)


def test_interval_has_a_polite_minimum(monkeypatch):
    monkeypatch.setenv("CROUS_SEARCH_URLS", SEARCH_URL)
    monkeypatch.setenv("CHECK_INTERVAL_MINUTES", "0.1")
    with pytest.raises(ConfigError):
        load_settings(env_file=None)


def test_email_settings_checked_only_when_needed(monkeypatch):
    monkeypatch.setenv("CROUS_SEARCH_URLS", SEARCH_URL)
    s = load_settings(env_file=None)  # fine without SMTP (dry run)
    with pytest.raises(ConfigError, match="SMTP_USER, SMTP_PASSWORD, MAIL_TO"):
        s.require_email()
