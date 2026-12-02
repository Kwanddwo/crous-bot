"""Command line entry point: python -m crous_bot [--once] [--dry-run] [--check] [--test-email]"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading

from .bot import Bot
from .config import ConfigError, load_settings
from .notifier import ConsoleNotifier, EmailNotifier, format_new_listings
from .scraper import ScrapeError, make_session
from .storage import load_state

log = logging.getLogger("crous_bot")


def dry_run(bot: Bot) -> int:
    """Show what is online now and what would be emailed. Writes nothing."""
    try:
        current = bot.fetch_all()
    except ScrapeError as exc:
        log.error("check failed: %s", exc)
        return 1
    print(f"\n{len(current)} listing(s) online across {len(bot.urls)} search(es):")
    for listing in current.values():
        print(f"  [{listing.id}] {listing.name} — {listing.price} — {listing.surface}")

    previous = load_state(bot.settings.state_file)
    if previous is None:
        print("\nNo state file yet: a real first run saves these as the baseline (no email).")
        return 0
    new = [listing for lid, listing in current.items() if lid not in previous]
    if new:
        bot.notifier.send(*format_new_listings(new, len(current)))
    else:
        print("\nNothing new since the last real check.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="crous-bot", description="Email alerts for new CROUS student housing listings."
    )
    parser.add_argument("--once", action="store_true", help="run a single check and exit")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="list what is online now; print instead of emailing, never write the state file",
    )
    parser.add_argument(
        "--test-email", action="store_true", help="send one test email to check SMTP settings"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="validate the configuration and fetch the searches once; sends and writes nothing",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    try:
        settings = load_settings()
        notifier = ConsoleNotifier() if args.dry_run else EmailNotifier(settings)
    except ConfigError as exc:
        log.error("configuration error: %s", exc)
        return 2

    if args.test_email:
        try:
            notifier.send("✅ CROUS bot : e-mail de test", "La configuration SMTP fonctionne.")
        except Exception as exc:  # smtplib raises several unrelated types
            log.error("test email failed: %s", exc)
            return 1
        return 0

    session = make_session()

    if args.dry_run or args.check:
        return dry_run(Bot(settings, ConsoleNotifier(), session, write_state=False))

    bot = Bot(settings, notifier, session)
    if args.once:
        return 0 if bot.run_once().ok else 1

    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    bot.run_forever(stop)
    return 0


if __name__ == "__main__":
    sys.exit(main())
