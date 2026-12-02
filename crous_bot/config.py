"""Settings, read from environment variables (or a local .env file)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


class ConfigError(Exception):
    """A required setting is missing or invalid."""


def _split(value: str) -> list[str]:
    """Split a list setting on commas and/or whitespace."""
    return [item for item in re.split(r"[\s,]+", value.strip()) if item]


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from exc


@dataclass(frozen=True)
class Settings:
    search_urls: list[str]
    interval_minutes: float = 5.0
    state_file: Path = Path("data/state.json")
    failure_alert_after: int = 3
    max_pages: int = 20

    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = field(default="", repr=False)
    mail_from: str = ""
    mail_to: list[str] = field(default_factory=list)

    def require_email(self) -> None:
        """Fail early, with a clear message, if email settings are incomplete."""
        missing = [
            name
            for name, value in (
                ("SMTP_USER", self.smtp_user),
                ("SMTP_PASSWORD", self.smtp_password),
                ("MAIL_TO", self.mail_to),
            )
            if not value
        ]
        if missing:
            raise ConfigError(
                "Missing email settings: "
                + ", ".join(missing)
                + " (see .env.example, or run with --dry-run)"
            )


def load_settings(env_file: str | os.PathLike | None = ".env") -> Settings:
    """Build Settings from the environment. Values already set in the
    environment win over the .env file (so systemd/Docker can override it)."""
    if env_file and Path(env_file).is_file():
        load_dotenv(env_file, override=False)

    urls = _split(os.environ.get("CROUS_SEARCH_URLS", ""))
    if not urls:
        raise ConfigError(
            "CROUS_SEARCH_URLS is empty: paste at least one search URL from "
            "https://trouverunlogement.lescrous.fr (see .env.example)"
        )
    for url in urls:
        if not url.startswith("https://trouverunlogement.lescrous.fr/"):
            raise ConfigError(f"Not a CROUS search URL: {url}")

    interval = _float("CHECK_INTERVAL_MINUTES", 5.0)
    if interval < 1:
        raise ConfigError("CHECK_INTERVAL_MINUTES must be at least 1 (be polite to the CROUS site)")

    smtp_user = os.environ.get("SMTP_USER", "").strip()
    return Settings(
        search_urls=urls,
        interval_minutes=interval,
        state_file=Path(os.environ.get("STATE_FILE", "data/state.json")),
        failure_alert_after=max(1, _int("FAILURE_ALERT_AFTER", 3)),
        max_pages=max(1, _int("MAX_PAGES", 20)),
        smtp_host=os.environ.get("SMTP_HOST", "smtp.gmail.com").strip(),
        smtp_port=_int("SMTP_PORT", 465),
        smtp_user=smtp_user,
        smtp_password=os.environ.get("SMTP_PASSWORD", ""),
        mail_from=os.environ.get("MAIL_FROM", "").strip() or smtp_user,
        mail_to=_split(os.environ.get("MAIL_TO", "")),
    )
