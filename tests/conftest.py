from __future__ import annotations

from pathlib import Path

import pytest

from crous_bot.config import Settings

FIXTURES = Path(__file__).parent / "fixtures"

SEARCH_URL = (
    "https://trouverunlogement.lescrous.fr/tools/48/search"
    "?bounds=2.3239701_47.1300959_2.4719573_47.0259507&locationName=Bourges+%2818000%29"
)


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


class FakeResponse:
    def __init__(self, status_code: int = 200, content: bytes = b""):
        self.status_code = status_code
        self.content = content


class FakeSession:
    """Serves canned responses by URL; any other URL is a 404."""

    def __init__(self, routes: dict[str, FakeResponse | Exception] | None = None):
        self.routes = dict(routes or {})
        self.calls: list[str] = []

    def get(self, url, timeout=None):
        self.calls.append(url)
        route = self.routes.get(url, FakeResponse(404, fixture_bytes("not_found.html")))
        if isinstance(route, Exception):
            raise route
        return route


class FakeNotifier:
    def __init__(self, fail: bool = False):
        self.sent: list[tuple[str, str]] = []
        self.fail = fail

    def send(self, subject: str, body: str) -> None:
        if self.fail:
            raise OSError("SMTP down")
        self.sent.append((subject, body))


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(search_urls=[SEARCH_URL], state_file=tmp_path / "state.json")
