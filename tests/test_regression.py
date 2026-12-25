"""Offline regression checks for EventLens.

Run from the project root: python -m pytest -q
All pages below are deliberately small, representative HTML fixtures, not
full downloaded copies of websites. Nothing makes network requests.
"""
import os
import time

import pytest
from bs4 import BeautifulSoup

from extraction.datetime_parser import parse_time_text, split_schema_datetime
from extraction.event import blank, put, combine, format_event, format_address, merge_records
from extraction.html_parser import extract_container, extract_html, extract_generic
from extraction.schema import extract_json_ld
from extraction.scraper import extract_page, detail_data


@pytest.fixture(autouse=True)
def fixed_test_timezone(monkeypatch):
    """Keep fixture expectations reproducible regardless of developer device."""
    if not hasattr(time, "tzset"):
        pytest.skip("These clock-time integration tests require time.tzset")
    old = os.environ.get("TZ")
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    yield
    if old is None:
        monkeypatch.delenv("TZ", raising=False)
    else:
        monkeypatch.setenv("TZ", old)
    time.tzset()


def soup(markup):
    return BeautifulSoup(markup, "html.parser")


@pytest.mark.parametrize("text,expected", [
    ("October 29, 2026, 8:00 AM - 12:00 PM", ("8:00 AM", "12:00 PM")),
    ("Sat, Nov 14 • 6:00 PM to 8:00 PM", ("6:00 PM", "8:00 PM")),
    ("Nov 28 • 11:00 AM", ("11:00 AM", None)),
])
def test_time_expressions(text, expected):
    assert parse_time_text(text) == expected


def test_iso_timestamp_with_local_offset():
    assert split_schema_datetime("2026-11-14T18:00:00-05:00") == ("2026-11-14", "6:00 PM")
    assert split_schema_datetime("2026-11-14") == ("2026-11-14", None)


def test_timezone_conversion_explicit_and_portable():
    # Explicit tz avoids depending on the CI machine's local timezone.
    from zoneinfo import ZoneInfo
    assert split_schema_datetime(
        "2026-11-14T23:00:00Z", timezone=ZoneInfo("America/New_York")
    ) == ("2026-11-14", "6:00 PM")


def test_address_is_not_duplicated():
    cases = [
        ("9 Pearl St, Northampton, MA 01060, USA, Northampton, MA", "Northampton", "MA", "01060",
         "9 Pearl St, Northampton, MA 01060, USA"),
        ("355 Russell St, Hadley, MA 01035, USA", "Hadley", "MA", "01035",
         "355 Russell St, Hadley, MA 01035, USA"),
        ("589 Granby Road", "South Hadley", "MA", None,
         "589 Granby Road, South Hadley, MA"),
        (None, "Hadley", "MA", None, "Hadley, MA"),
    ]
    for street, city, state, postal, expected in cases:
        assert format_address({"street_address": street, "city": city,
                               "state": state, "postal_code": postal}) == expected


def test_final_json_contract():
    event = blank()
    for field, value in {"title": "Test event", "start_date": "2026-11-14",
                         "start_time": "6:00 PM", "end_time": "8:00 PM",
                         "street_address": "9 Pearl St", "city": "Northampton",
                         "state": "MA", "event_url": "https://example.com/e/1"}.items():
        put(event, field, value, "fixture")
    result = format_event(event)
    assert set(result) == {"title", "description", "start_date", "end_date",
                           "start_time", "end_time", "address", "venue", "event_url"}
    assert result["address"] == "9 Pearl St, Northampton, MA"
    assert "field_sources" not in result


def test_missing_values_do_not_overwrite_good_values():
    first, second = blank(), blank()
    put(first, "start_time", "6:00 PM", "json_ld")
    put(second, "start_time", None, "detail_html")
    put(second, "end_time", "8:00 PM", "detail_html")
    combine(first, second)
    assert (first["start_time"], first["end_time"]) == ("6:00 PM", "8:00 PM")
    assert first["field_sources"]["start_time"] == "json_ld"
    assert first["field_sources"]["end_time"] == "detail_html"


def test_eventbrite_structured_timestamp_and_location():
    html = '''<script type="application/ld+json">{"@context":"https://schema.org",
    "@type":"Event","name":"Concert","startDate":"2026-11-14T18:00:00-05:00",
    "endDate":"2026-11-14T20:00:00-05:00",
    "url":"/e/concert","location":{"@type":"Place","name":"Venue",
    "address":{"streetAddress":"9 Pearl St","addressLocality":"Northampton",
    "addressRegion":"MA","postalCode":"01060"}}}</script>'''
    records = extract_json_ld(soup(html), "https://example.com/events")
    assert len(records) == 1
    event = records[0]
    assert (event["start_time"], event["end_time"]) == ("6:00 PM", "8:00 PM")
    assert event["event_url"] == "https://example.com/e/concert"
    assert format_event(event)["address"] == "9 Pearl St, Northampton, MA, 01060"


def test_amherst_hidden_timestamp_and_visible_schedule():
    html = '''<li><h3>Community Class</h3>
      <div class="subHeader"><div class="date">November 14, 2026, 8:00 AM - 12:00 PM</div></div>
      <div class="hidden" itemscope itemtype="http://schema.org/Event">
        <span itemprop="name">Community Class</span>
        <meta itemprop="startDate" content="2026-11-14T08:00:00" />
        <span itemprop="location">Community Center</span>
      </div>
      <a href="/Calendar.aspx?EID=123">More Details</a></li>'''
    node = soup(html).select_one('[itemscope]')
    event = extract_container(node, "https://www.amherstma.gov/calendar.aspx?CID=20")
    assert event["start_date"] == "2026-11-14"
    assert (event["start_time"], event["end_time"]) == ("8:00 AM", "12:00 PM")
    assert "EID=123" in event["event_url"]


def test_squarespace_start_end_time_tags():
    html = '''<article class="eventlist-event">
      <h2><a class="eventlist-title-link" href="/events/music">Music Night</a></h2>
      <time class="event-date" datetime="2026-11-14">Nov 14</time>
      <span class="event-time-localized"><time class="event-time-localized-start">7:00 PM</time>
      <time class="event-time-localized-end">9:00 PM</time></span></article>'''
    events = extract_html(soup(html), "https://example.com")
    assert len(events) == 1
    assert (events[0]["start_time"], events[0]["end_time"]) == ("7:00 PM", "9:00 PM")


def test_generic_unfamiliar_cards():
    html = '''<main><section>
    <div class="tile"><h3><a href="/e/concert">Concert Evening</a></h3><div>November 5, 2026</div></div>
    <div class="tile"><h3><a href="/e/workshop">Painting Workshop</a></h3><div>November 7, 2026</div></div>
    </section></main>'''
    events = extract_generic(soup(html), "https://example.com")
    assert {e["title"] for e in events} == {"Concert Evening", "Painting Workshop"}


def test_detail_page_html_time_range():
    html = '''<main><time datetime="2026-10-31T20:00:00-04:00">Saturday, October 31 • 8 PM - 2 AM</time></main>'''
    details = detail_data(soup(html), "https://example.com/e/halloween")
    assert (details["start_time"], details["end_time"]) == ("8:00 PM", "2:00 AM")


def test_listing_and_detail_merging_offline():
    listing = soup('''<script type="application/ld+json">{"@type":"Event",
    "name":"Workshop","startDate":"2026-11-14","url":"/e/workshop"}</script>''')
    detail = '''<script type="application/ld+json">{"@type":"Event",
    "name":"Workshop","startDate":"2026-11-14T18:00:00-05:00",
    "endDate":"2026-11-14T20:00:00-05:00","url":"/e/workshop"}</script>'''

    class FakeResponse:
        text = detail
        def raise_for_status(self):
            pass

    class FakeSession:
        calls = []
        def get(self, url, timeout=20):
            self.calls.append(url)
            return FakeResponse()

    session = FakeSession()
    records = extract_page(listing, "https://example.com/events", session=session,
                           enrich=True, max_details=1, delay=0)
    assert len(records) == 1
    assert (records[0]["start_time"], records[0]["end_time"]) == ("6:00 PM", "8:00 PM")
    assert session.calls == ["https://example.com/e/workshop"]
