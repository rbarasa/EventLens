"""Coordinate event extraction, record matching, and optional enrichment."""
import logging
import time
from urllib.parse import urlparse, urljoin, urldefrag, urlsplit, urlunsplit
import requests
from bs4 import BeautifulSoup

from event import blank, put, combine, merge_records
from schema import extract_json_ld
from html_parser import extract_html, extract_generic, extract_container
from datetime_parser import extract_html_time_range, extract_times_from_element

LOG = logging.getLogger("eventlens")

def normalize_event_url(url, base):
    absolute_url = urldefrag(urljoin(base, url))[0]
    parts = urlsplit(absolute_url)

    return urlunsplit((
        parts.scheme.lower(),
        parts.netloc.lower(),
        parts.path.rstrip("/"),
        "",
        ""
    ))

def enrich_listing_times(soup, base, records):
    """Fill missing event times from their matching listing cards."""
    events_by_url = {
        normalize_event_url(event["event_url"], base): event
        for event in records
        if event.get("event_url")
    }

    for anchor in soup.select("a[href]"):
        url = normalize_event_url(anchor["href"], base)
        event = events_by_url.get(url)

        if not event or (
            event["start_time"] is not None
            and event["end_time"] is not None
        ):
            continue

        node = anchor

        for _ in range(6):
            node = node.parent

            if node is None or node.name in ("body", "html"):
                break

            text = node.get_text(" ", strip=True)

            if len(text) > 1200:
                break

            links = node.select("a[href]")

            # Avoid containers that include unrelated event links.
            event_links = {
                normalize_event_url(link["href"], base)
                for link in links
                if link.has_attr("href")
            } & events_by_url.keys()

            if len(event_links) > 1:
                break

            start, end = extract_times_from_element(node)

            if start:
                for field, value in (
                    ("start_time", start),
                    ("end_time", end)
                ):
                    if value and event[field] is None:
                        put(event, field, value, "listing_html")

                break

    return records

def fetch(session, url, timeout=20):
    response = session.get(url, timeout=timeout)
    response.raise_for_status()
    return BeautifulSoup(response.text, "html.parser")

def detail_data(soup, base):
    records = extract_json_ld(soup, base)
    # Event detail pages often contain schema data even when the listing does not.
    if records:
        event = blank()
        for record in records:
            combine(event, record)
    else:
        event = blank()
    main = soup.select_one("article.eventitem, article.event, main article, main")
    if main:
        combine(event, extract_container(main, base))
    # Extract time ranges from HTML when JSON LD is incomplete.
    html_times = extract_html_time_range(soup)

    for field, value in html_times.items():
        put(event, field, value, "detail_html")
    return event

def extract_page(soup, base, session=None, enrich=False, max_details=30, delay=0.25):
    structured = extract_json_ld(soup, base)
    known_html = extract_html(soup, base)
    generic = extract_generic(soup, base) if not known_html and not structured else []
    LOG.info("Extraction: %d structured, %d known HTML, %d generic DOM", len(structured), len(known_html), len(generic))
    records = merge_records(structured, known_html, generic)
    records = enrich_listing_times(soup, base, records)
    if not records:
        LOG.warning("No recognizable events. The page may be a homepage, script rendered, blocked, or use an unsupported layout.")
    if enrich and session:
        count = 0
        for event in records:
            missing = any(event[key] is None for key in ("venue", "street_address", "description", "start_time", "end_time"))
            detail_url = event["event_url"]
            if not (missing and detail_url and count < max_details):
                continue
            # Only follow URLs on the same site, to avoid fetching arbitrary third-party pages.
            if urlparse(detail_url).hostname != urlparse(base).hostname:
                continue
            count += 1
            try:
                # Fetch the individual event page
                detail_soup = fetch(session, detail_url)
                
                # Extract and combine event details
                details = detail_data(detail_soup, detail_url)
                combine(event, details)

            except requests.RequestException as exc:
                LOG.warning("Detail request failed %s: %s", detail_url, exc)
            if delay:
                time.sleep(delay)
    return records
