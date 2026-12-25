
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from extraction.scraper import extract_page
from extraction.event import format_event


FIXTURES = Path(__file__).parent / "fixtures"

SITES = {
    "amherst": "https://www.amherstma.gov/calendar.aspx?CID=20",
    "theblock": "https://www.theblocknm.com/events",
    "meetup": "https://www.meetup.com/find/?location=us--ma--amherst",
    "eventbrite": "https://www.eventbrite.com/d/ma--amherst-center/all-events/",
}


def load_events(site):
    html = (FIXTURES / f"{site}.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")

    records = extract_page(soup, SITES[site], enrich=False)

    return [format_event(record) for record in records]


@pytest.mark.parametrize("site", SITES)
def test_events_are_extracted(site):
    events = load_events(site)

    assert len(events) > 0, f"No events extracted from {site}"


@pytest.mark.parametrize("site", SITES)
def test_required_fields(site):
    events = load_events(site)

    for event in events:
        assert event["title"], f"Missing title in {site}"
        assert event["start_date"], f"Missing start date for {event['title']}"
        assert event["event_url"], f"Missing URL for {event['title']}"


@pytest.mark.parametrize("site", SITES)
def test_output_fields(site):
    expected = {
        "title",
        "description",
        "start_date",
        "end_date",
        "start_time",
        "end_time",
        "address",
        "venue",
        "event_url",
    }

    for event in load_events(site):
        assert set(event) == expected


def test_meetup_addresses_are_not_duplicated():
    events = load_events("meetup")

    for event in events:
        address = event["address"] or ""

        assert ", Northampton, MA, Northampton, MA" not in address
        assert ", Hadley, MA, Hadley, MA" not in address


def test_amherst_dates_are_normalized():
    events = load_events("amherst")

    for event in events:
        assert len(event["start_date"]) == 10
        assert event["start_date"][4] == "-"
        assert event["start_date"][7] == "-"
