"""Email notifications."""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from typing import Protocol

from .config import Settings
from .scraper import Listing

log = logging.getLogger(__name__)


class Notifier(Protocol):
    def send(self, subject: str, body: str) -> None: ...


class EmailNotifier:
    def __init__(self, settings: Settings):
        settings.require_email()
        self.s = settings

    def send(self, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.s.mail_from
        msg["To"] = ", ".join(self.s.mail_to)
        msg.set_content(body)

        context = ssl.create_default_context()
        if self.s.smtp_port == 465:
            with smtplib.SMTP_SSL(self.s.smtp_host, 465, context=context, timeout=30) as smtp:
                smtp.login(self.s.smtp_user, self.s.smtp_password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=30) as smtp:
                smtp.starttls(context=context)
                smtp.login(self.s.smtp_user, self.s.smtp_password)
                smtp.send_message(msg)
        log.info("email sent to %d recipient(s): %s", len(self.s.mail_to), subject)


class ConsoleNotifier:
    """Prints instead of sending (used by --dry-run)."""

    def send(self, subject: str, body: str) -> None:
        print(f"\n--- [dry run] email: {subject} ---\n{body}\n--- end ---\n")


def format_new_listings(new: list[Listing], total: int) -> tuple[str, str]:
    words = "nouveaux logements" if len(new) > 1 else "nouveau logement"
    subject = f"🚨 {len(new)} {words} CROUS"
    lines = [f"{len(new)} {words} (total en ligne : {total})", ""]
    for listing in new:
        lines += [
            listing.name,
            f"Adresse : {listing.address or '?'}",
            f"Prix : {listing.price or '?'}",
            f"Surface : {listing.surface or '?'}",
            f"Lien : {listing.url}",
            "",
        ]
    return subject, "\n".join(lines)
