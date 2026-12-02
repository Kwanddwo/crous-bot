"""Fetch and parse CROUS search result pages.

The parser is strict on purpose: if a page does not look like a search
result page, it raises instead of returning "0 listings". Treating a broken
page as an empty one would wipe the saved state and, once the page comes
back, re-announce every listing as new.
"""

from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger(__name__)

BASE_URL = "https://trouverunlogement.lescrous.fr"
USER_AGENT = "Mozilla/5.0 (compatible; crous-bot/2.0; personal housing alert)"
TIMEOUT = (10, 30)  # (connect, read) seconds

_TOOL_ID_RE = re.compile(r"/tools/(\d+)/")
_ACCOMMODATION_ID_RE = re.compile(r"/accommodations/(\d+)")
_COUNT_RE = re.compile(r"(\d[\d\s]*)\s+logements?\s+trouvés?", re.I)


class ScrapeError(Exception):
    """The page could not be fetched or understood."""


class PageNotFound(ScrapeError):
    """The search URL returned 404 (usually: CROUS opened a new campaign)."""


class LayoutChanged(ScrapeError):
    """The page loaded but no longer looks like a search result page."""


@dataclass(frozen=True)
class Listing:
    id: str
    name: str
    address: str
    price: str
    surface: str
    url: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class SearchPage:
    listings: list[Listing]
    announced_total: int
    next_url: str | None


def make_session() -> requests.Session:
    """HTTP session that retries transient errors with exponential backoff."""
    retry = Retry(
        total=3,
        backoff_factor=2,  # retries after 0s, 4s, then 8s
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def _text(node) -> str:
    return node.get_text(" ", strip=True) if node else ""


def _parse_card(card) -> Listing | None:
    title = card.select_one(".fr-card__title")
    link = title.find("a", href=True) if title else None
    if not link:
        return None
    match = _ACCOMMODATION_ID_RE.search(link["href"])
    if not match:
        return None

    surface = ""
    for detail in card.select(".fr-card__detail"):
        txt = _text(detail)
        if "m²" in txt:
            surface = txt
            break

    return Listing(
        id=match.group(1),
        name=_text(title),
        address=_text(card.select_one(".fr-card__desc")),
        price=_text(card.select_one(".fr-badge")),
        surface=surface,
        url=urljoin(BASE_URL, link["href"]),
    )


def parse_search_page(html: str | bytes, page_url: str = BASE_URL) -> SearchPage:
    """Parse one page of search results.

    Raises PageNotFound / LayoutChanged instead of guessing.
    """
    soup = BeautifulSoup(html, "html.parser")

    title = _text(soup.title)
    if title.lower().startswith("page non trouvée"):
        raise PageNotFound("CROUS returned its 'Page non trouvée' page")

    # The results heading says "4 logements trouvés pour Bourges" or
    # "Aucun logement trouvé pour Paris". If it is missing, the page is not
    # what we expect, so we stop here.
    heading = soup.select_one("h2.SearchResults-desktop") or soup.select_one(
        "h2.SearchResults-mobile"
    )
    if heading is None:
        raise LayoutChanged(f"no results heading found (page title: {title[:80]!r})")
    heading_text = _text(heading)
    if heading_text.lower().startswith("aucun"):
        announced = 0
    else:
        count = _COUNT_RE.search(heading_text)
        if not count:
            raise LayoutChanged(f"cannot read the result count from {heading_text!r}")
        announced = int(re.sub(r"\D", "", count.group(1)))

    listings = [listing for card in soup.select(".fr-card") if (listing := _parse_card(card))]
    if announced > 0 and not listings:
        raise LayoutChanged(f"page announces {announced} listings but none could be parsed")

    next_url = None
    nxt = soup.select_one("a.fr-pagination__link--next[href]")
    if nxt and nxt.get("aria-disabled") != "true":
        next_url = urljoin(page_url, nxt["href"])

    return SearchPage(listings=listings, announced_total=announced, next_url=next_url)


def _get(session: requests.Session, url: str) -> bytes:
    try:
        response = session.get(url, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise ScrapeError(f"network error on {url}: {exc}") from exc
    if response.status_code == 404:
        raise PageNotFound(f"404 on {url}")
    if response.status_code >= 400:
        raise ScrapeError(f"HTTP {response.status_code} on {url}")
    # Return raw bytes: the server sends no charset header, so requests would
    # decode the page as ISO-8859-1 and turn "€" into "â‚¬". BeautifulSoup reads
    # the charset declared inside the HTML instead.
    return response.content


def fetch_search(session: requests.Session, url: str, max_pages: int = 20) -> list[Listing]:
    """Fetch every page of one search."""
    listings: list[Listing] = []
    page_url: str | None = url
    announced = 0
    pages = 0
    while page_url and pages < max_pages:
        page = parse_search_page(_get(session, page_url), page_url)
        if pages == 0:
            announced = page.announced_total
        listings.extend(page.listings)
        page_url = page.next_url
        pages += 1

    if page_url:
        log.warning("stopped after %d pages on %s (MAX_PAGES)", max_pages, url)
    elif len(listings) != announced:
        log.warning("%s: site announced %d listings, parsed %d", url, announced, len(listings))
    return listings


def current_tool_id(session: requests.Session) -> str:
    """The id of the current housing campaign, read from the home page.

    CROUS changes it every year (/tools/45/ -> /tools/48/ ...), which is what
    makes old search URLs return 404.
    """
    html = _get(session, BASE_URL + "/").decode("utf-8", errors="replace")
    match = re.search(r"/tools/(\d+)/search", html)
    if not match:
        raise LayoutChanged("cannot find the current campaign on the CROUS home page")
    return match.group(1)


def with_tool_id(url: str, tool_id: str) -> str:
    return _TOOL_ID_RE.sub(f"/tools/{tool_id}/", url, count=1)
