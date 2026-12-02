"""The listings seen at the last successful check, saved as JSON."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

STATE_VERSION = 1


def load_state(path: Path) -> dict[str, dict] | None:
    """Return {listing_id: listing} from the last check, or None if there is
    no usable state yet (first run, or an unreadable file)."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        listings = data["listings"]
        if not isinstance(listings, dict):
            raise TypeError("'listings' is not an object")
        return listings
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.error("state file %s is unreadable (%s); starting from a fresh baseline", path, exc)
        return None


def save_state(path: Path, listings: dict[str, dict]) -> None:
    """Write the state atomically: a crash mid-write never leaves a half file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": STATE_VERSION,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "listings": listings,
    }
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
