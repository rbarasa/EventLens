"""Coordinate event extraction, record matching, and optional enrichment."""
import logging
import time
from urllib.parse import urlparse, urljoin, urldefrag, urlsplit, urlunsplit
import requests
from bs4 import BeautifulSoup

from extraction.event import blank, put, combine, merge_records
from extraction.schema import extract_json_ld, extract_embedded_datetimes
from extraction.html_parser import extract_html, extract_generic, extract_container, extract_fragment_events, extract_detail_description
from extraction.datetime_parser import extract_html_time_range, extract_times_from_element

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


def merge_descriptions(short_description, full_description):
    short = (short_description or "").strip()
    full = (full_description or "").strip()

    if not short:
        return full or None

    if not full:
        return short

    # Avoid duplicating identical descriptions
    if short.casefold() == full.casefold():
        return short

    # Avoid duplication if the full description already contains the short one
    if short.rstrip(".!?").casefold() in full.casefold():
        return full

    # Ensure proper punctuation before combining
    if not short.endswith((".", "!", "?")):
        short += "."

    return f"{short} {full}"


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
        
    description = extract_detail_description(soup)

    if description:
        event["description"] = merge_descriptions(
            event.get("description"),
            description
        )
        
    embedded_times = extract_embedded_datetimes(soup, base)
    for field, value in embedded_times.items():
        put(event, field, value, "embedded_json")

    return event

def render_detail(page, url, timeout=15000):
    """Render an event detail page."""

    page.goto(
        url,
        wait_until="domcontentloaded",
        timeout=timeout
    )

    # Wait briefly for the JavaScript application.
    try:
        page.locator(
            ".csDetail, [itemtype*='Event'], "
            "[itemprop='description']"
        ).first.wait_for(
            state="visible",
            timeout=3000
        )
    except Exception:
        pass

    return BeautifulSoup(page.content(), "html.parser")

def extract_page(soup, base, session=None, enrich=False, max_details=30, delay=0.25):
    structured = extract_json_ld(soup, base)
    known_html = extract_html(soup, base)
    generic = extract_generic(soup, base) if not known_html and not structured else []
    if not structured and not known_html and not generic:
        generic = extract_fragment_events(soup, base)
    records = merge_records(structured, known_html, generic)
    records = enrich_listing_times(soup, base, records)
    if not records:
        LOG.warning("No recognizable events. The page may be a homepage, script rendered, blocked, or use an unsupported layout.")
    
    if enrich and session:
        count = 0
        playwright = None
        browser = None
        browser_page = None

        try:
            for event in records:
                missing = any(
                    event.get(field) is None
                    for field in (
                        "description",
                        "start_time",
                        "end_time",
                        "street_address"
                    )
                )

                detail_url = event.get("event_url")

                if not (
                    detail_url
                    and count < max_details
                ):
                    continue

                # Keep enrichment restricted to the original website.
                if urlparse(detail_url).hostname != urlparse(base).hostname:
                    continue

                count += 1

                try:
                    # JavaScript routes require browser rendering.
                    fragment = urlsplit(detail_url).fragment
                    needs_browser = fragment.startswith("!/")

                    if needs_browser:
                        # Launch only when the first browser detail is needed.
                        if browser is None:
                            from playwright.sync_api import sync_playwright
                            
                            playwright = sync_playwright().start()
                            browser = playwright.chromium.launch(
                                headless=True
                            )
                            browser_page = browser.new_page()

                        detail_soup = render_detail(
                            browser_page,
                            detail_url
                        )

                    else:
                        # Preserve the existing HTTP extraction path.
                        detail_soup = fetch(session, detail_url)
                        
                    details = detail_data(detail_soup, detail_url)

                    combine(event, details)

                    # Combine listing and detail descriptions.
                    new_description = details.get("description")

                    if new_description:
                        event["description"] = merge_descriptions(
                            event.get("description"),
                            new_description
                        )
                        event["field_sources"]["description"] = "merged_description"

                except Exception as exc:
                    LOG.warning(
                        "Detail enrichment failed for %s: %s",
                        detail_url,
                        exc
                    )

                if delay:
                    time.sleep(delay)

        finally:
            if browser is not None:
                browser.close()

            if playwright is not None:
                playwright.stop()

    return records

def fetch_rendered(url, timeout=30000):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)

        try:
            page = browser.new_page()
            page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=timeout
            )

            page.wait_for_timeout(5000)
            
            return BeautifulSoup(page.content(), "html.parser")

        finally:
            browser.close()
