"""One check cycle, and the loop that repeats it."""

from __future__ import annotations

import logging
import random
import threading
from dataclasses import dataclass

import requests

from .config import Settings
from .notifier import Notifier, format_new_listings
from .scraper import (
    Listing,
    PageNotFound,
    ScrapeError,
    current_tool_id,
    fetch_search,
    with_tool_id,
)
from .storage import load_state, save_state

log = logging.getLogger(__name__)


@dataclass
class CycleResult:
    ok: bool
    total: int = 0
    new: int = 0
    baseline: bool = False


class Bot:
    def __init__(
        self,
        settings: Settings,
        notifier: Notifier,
        session: requests.Session,
        *,
        write_state: bool = True,
    ):
        self.settings = settings
        self.notifier = notifier
        self.session = session
        self.write_state = write_state
        self.urls = list(settings.search_urls)
        self.consecutive_failures = 0

    # --- scraping -----------------------------------------------------------

    def _fetch_one(self, index: int) -> list[Listing]:
        url = self.urls[index]
        try:
            return fetch_search(self.session, url, self.settings.max_pages)
        except PageNotFound:
            # Most likely CROUS opened a new yearly campaign: follow it once.
            new_url = with_tool_id(url, current_tool_id(self.session))
            if new_url == url:
                raise
            log.warning(
                "search URL moved to a new CROUS campaign:\n  old: %s\n  new: %s\n"
                "Update CROUS_SEARCH_URLS to make this permanent.",
                url,
                new_url,
            )
            listings = fetch_search(self.session, new_url, self.settings.max_pages)
            self.urls[index] = new_url
            return listings

    def fetch_all(self) -> dict[str, Listing]:
        """Every listing across all searches, deduplicated by listing id.
        Raises if ANY search fails, so a partial result never reaches the state."""
        found: dict[str, Listing] = {}
        for index in range(len(self.urls)):
            for listing in self._fetch_one(index):
                found[listing.id] = listing
        return found

    # --- one cycle ----------------------------------------------------------

    def run_once(self) -> CycleResult:
        try:
            current = self.fetch_all()
        except (ScrapeError, requests.RequestException) as exc:
            self._on_failure(exc)
            return CycleResult(ok=False)

        self._on_success()

        previous = load_state(self.settings.state_file)
        if previous is None:
            log.info(
                "first check: %d listing(s) saved as the baseline; "
                "you will be emailed about listings that appear from now on",
                len(current),
            )
            self._save(current)
            return CycleResult(ok=True, total=len(current), baseline=True)

        new = [listing for lid, listing in current.items() if lid not in previous]
        log.info("%d listing(s) online, %d new", len(current), len(new))

        if new:
            subject, body = format_new_listings(new, len(current))
            try:
                self.notifier.send(subject, body)
            except Exception:
                # Do not save: the same listings stay "new" and the email is
                # retried at the next check instead of being lost.
                log.exception("could not send the alert; will retry next check")
                return CycleResult(ok=False, total=len(current), new=len(new))

        self._save(current)
        return CycleResult(ok=True, total=len(current), new=len(new))

    def run_once_safely(self) -> CycleResult:
        """run_once, but an unexpected bug (disk full, parser crash...) is
        logged and counted as a failed check instead of stopping the loop."""
        try:
            return self.run_once()
        except Exception as exc:
            log.exception("unexpected error during the check")
            self._on_failure(exc)
            return CycleResult(ok=False)

    def _save(self, current: dict[str, Listing]) -> None:
        if self.write_state:
            save_state(
                self.settings.state_file, {lid: item.to_dict() for lid, item in current.items()}
            )

    # --- health alerts --------------------------------------------------------

    def _on_failure(self, exc: Exception) -> None:
        self.consecutive_failures += 1
        log.error("check failed (%d in a row): %s", self.consecutive_failures, exc)
        if self.consecutive_failures == self.settings.failure_alert_after:
            self._alert(
                "⚠️ CROUS bot : la surveillance ne fonctionne plus",
                f"Les {self.consecutive_failures} dernières vérifications ont échoué.\n"
                f"Dernière erreur : {exc}\n\n"
                "Aucune alerte logement ne sera envoyée tant que le problème persiste.\n"
                "Un e-mail sera envoyé quand tout refonctionne.",
            )

    def _on_success(self) -> None:
        if self.consecutive_failures >= self.settings.failure_alert_after:
            self._alert(
                "✅ CROUS bot : la surveillance refonctionne",
                f"Reprise après {self.consecutive_failures} vérifications en échec.",
            )
        self.consecutive_failures = 0

    def _alert(self, subject: str, body: str) -> None:
        try:
            self.notifier.send(subject, body)
        except Exception:
            log.exception("could not send the health alert")

    # --- loop -----------------------------------------------------------------

    def run_forever(self, stop: threading.Event) -> None:
        log.info(
            "watching %d search(es), every %.0f min", len(self.urls), self.settings.interval_minutes
        )
        while not stop.is_set():
            self.run_once_safely()
            # +/-10% jitter so requests do not hit the site at fixed times.
            delay = self.settings.interval_minutes * 60 * random.uniform(0.9, 1.1)
            stop.wait(delay)
        log.info("stopped")
