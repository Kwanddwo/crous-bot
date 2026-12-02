import pytest
import requests

from crous_bot.scraper import (
    LayoutChanged,
    PageNotFound,
    ScrapeError,
    fetch_search,
    parse_search_page,
    with_tool_id,
)

from .conftest import SEARCH_URL, FakeResponse, FakeSession, fixture_bytes


def test_parses_listings_with_all_fields():
    page = parse_search_page(fixture_bytes("search_bourges.html"))

    assert page.announced_total == 4
    assert len(page.listings) == 4
    assert page.next_url is None

    amaryllis = next(item for item in page.listings if item.id == "693")
    assert amaryllis.name == "AMARYLLIS"
    assert amaryllis.address == "68 boulevard Lahitolle 18000 BOURGES"
    assert amaryllis.price == "261 €"  # decoded correctly, not "261 â‚¬"
    assert "m²" in amaryllis.surface
    assert amaryllis.url == "https://trouverunlogement.lescrous.fr/tools/48/accommodations/693"


def test_empty_search_is_a_valid_zero():
    page = parse_search_page(fixture_bytes("search_empty.html"))
    assert page.announced_total == 0
    assert page.listings == []


def test_not_found_page_raises():
    with pytest.raises(PageNotFound):
        parse_search_page(fixture_bytes("not_found.html"))


def test_unknown_page_raises_instead_of_returning_zero():
    with pytest.raises(LayoutChanged):
        parse_search_page(b"<html><head><title>Maintenance</title></head><body></body></html>")


def test_announced_listings_but_no_cards_raises():
    html = fixture_bytes("search_bourges.html").replace(b"fr-card__title", b"renamed-title")
    with pytest.raises(LayoutChanged):
        parse_search_page(html)


def test_reads_next_page_link():
    page = parse_search_page(fixture_bytes("search_page1_of_9.html"))
    assert page.announced_total > len(page.listings)
    assert page.next_url is not None and "page=2" in page.next_url


def test_fetch_search_follows_pagination():
    page1 = fixture_bytes("search_page1_of_9.html")
    first = parse_search_page(page1)
    # Serve page 1, then a last page (Bourges fixture has no next link).
    session = FakeSession(
        {
            SEARCH_URL: FakeResponse(200, page1),
            first.next_url: FakeResponse(200, fixture_bytes("search_bourges.html")),
        }
    )
    listings = fetch_search(session, SEARCH_URL)
    assert session.calls == [SEARCH_URL, first.next_url]
    assert len(listings) == len(first.listings) + 4


def test_fetch_search_respects_max_pages():
    page1 = fixture_bytes("search_page1_of_9.html")
    next_url = parse_search_page(page1).next_url
    session = FakeSession(
        {SEARCH_URL: FakeResponse(200, page1), next_url: FakeResponse(200, page1)}
    )
    fetch_search(session, SEARCH_URL, max_pages=1)
    assert session.calls == [SEARCH_URL]


def test_http_404_raises_page_not_found():
    with pytest.raises(PageNotFound):
        fetch_search(FakeSession(), SEARCH_URL)


def test_server_error_raises():
    session = FakeSession({SEARCH_URL: FakeResponse(503, b"")})
    with pytest.raises(ScrapeError):
        fetch_search(session, SEARCH_URL)


def test_network_error_is_wrapped():
    session = FakeSession({SEARCH_URL: requests.ConnectionError("boom")})
    with pytest.raises(ScrapeError):
        fetch_search(session, SEARCH_URL)


def test_with_tool_id():
    assert with_tool_id(SEARCH_URL.replace("/48/", "/45/"), "48") == SEARCH_URL
