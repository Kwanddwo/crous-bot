from dataclasses import replace

import requests

from crous_bot.bot import Bot
from crous_bot.scraper import BASE_URL
from crous_bot.storage import load_state, save_state

from .conftest import SEARCH_URL, FakeNotifier, FakeResponse, FakeSession, fixture_bytes

BOURGES = FakeResponse(200, fixture_bytes("search_bourges.html"))


def make_bot(settings, routes, notifier=None):
    notifier = notifier or FakeNotifier()
    return Bot(settings, notifier, FakeSession(routes)), notifier


def test_first_run_saves_baseline_without_email(settings):
    bot, notifier = make_bot(settings, {SEARCH_URL: BOURGES})
    result = bot.run_once()
    assert result.ok and result.baseline and result.total == 4
    assert notifier.sent == []
    state = load_state(settings.state_file)
    assert len(state) == 4 and state["693"]["name"] == "AMARYLLIS"


def test_only_new_listings_are_emailed(settings):
    bot, notifier = make_bot(settings, {SEARCH_URL: BOURGES})
    bot.run_once()
    state = load_state(settings.state_file)
    state.pop("693")  # pretend AMARYLLIS was not online last time
    save_state(settings.state_file, state)

    result = bot.run_once()

    assert result.new == 1
    assert len(notifier.sent) == 1
    subject, body = notifier.sent[0]
    assert "1 nouveau logement" in subject
    assert "AMARYLLIS" in body and "261 €" in body


def test_nothing_new_sends_nothing(settings):
    bot, notifier = make_bot(settings, {SEARCH_URL: BOURGES})
    bot.run_once()
    assert bot.run_once().new == 0
    assert notifier.sent == []


def test_failed_check_never_touches_state(settings):
    bot, _ = make_bot(settings, {SEARCH_URL: BOURGES})
    bot.run_once()
    before = settings.state_file.read_text(encoding="utf-8")

    bot.session.routes[SEARCH_URL] = FakeResponse(200, b"<html><title>Maintenance</title></html>")
    assert bot.run_once().ok is False
    assert settings.state_file.read_text(encoding="utf-8") == before


def test_one_failing_search_skips_the_whole_cycle(settings):
    other = SEARCH_URL.replace("Bourges", "Blois")
    settings = replace(settings, search_urls=[SEARCH_URL, other])
    bot, _ = make_bot(settings, {SEARCH_URL: BOURGES, other: requests.ConnectionError("down")})
    assert bot.run_once().ok is False
    assert not settings.state_file.exists()


def test_email_failure_keeps_listings_new_for_retry(settings):
    bot, _ = make_bot(settings, {SEARCH_URL: BOURGES})
    bot.run_once()
    state = load_state(settings.state_file)
    state.pop("693")
    save_state(settings.state_file, state)

    bot.notifier = FakeNotifier(fail=True)
    assert bot.run_once().ok is False
    assert "693" not in load_state(settings.state_file)  # still pending

    bot.notifier = FakeNotifier()
    assert bot.run_once().new == 1
    assert "693" in load_state(settings.state_file)


def test_health_alert_once_after_threshold_then_recovery(settings):
    settings = replace(settings, failure_alert_after=3)
    bot, notifier = make_bot(settings, {SEARCH_URL: requests.ConnectionError("down")})

    for _ in range(5):
        bot.run_once()
    assert [s for s, _ in notifier.sent] == ["⚠️ CROUS bot : la surveillance ne fonctionne plus"]

    bot.session.routes[SEARCH_URL] = BOURGES
    bot.run_once()
    assert notifier.sent[-1][0] == "✅ CROUS bot : la surveillance refonctionne"
    assert bot.consecutive_failures == 0


def test_follows_new_yearly_campaign(settings):
    old_url = SEARCH_URL.replace("/tools/48/", "/tools/45/")
    settings = replace(settings, search_urls=[old_url])
    home = FakeResponse(200, b'<a href="/tools/48/search">Rechercher</a>')
    bot, _ = make_bot(settings, {BASE_URL + "/": home, SEARCH_URL: BOURGES})

    result = bot.run_once()

    assert result.ok and result.total == 4
    assert bot.urls == [SEARCH_URL]  # remembered for the next checks


def test_dry_run_mode_writes_nothing(settings):
    bot = Bot(settings, FakeNotifier(), FakeSession({SEARCH_URL: BOURGES}), write_state=False)
    assert bot.run_once().ok
    assert not settings.state_file.exists()


def test_unexpected_error_does_not_stop_the_loop(settings, monkeypatch):
    bot, _ = make_bot(settings, {SEARCH_URL: BOURGES})

    def crash(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("crous_bot.bot.save_state", crash)
    result = bot.run_once_safely()
    assert result.ok is False
    assert bot.consecutive_failures == 1
