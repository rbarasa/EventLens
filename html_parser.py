
"""Recognize event cards in known or unfamiliar HTML layouts."""

import re
from bs4 import Tag

from event import blank, cleaned, put, absolute
from datetime_parser import get_event_times, parse_date, DATE_PATTERN


CONTAINERS = (
    ".eventlist-event",
    ".event-card",
    ".event-item",
    ".event-listing",
    ".calendar-event",
    "article.event",
    "li.event",
    '[itemtype$="/Event"]'
)

SELECTORS = {
    "title": (
        ".eventlist-title-link",
        ".event-title",
        '[itemprop="name"]',
        "h1", "h2", "h3"
    ),
    "description": (
        ".eventlist-description",
        ".event-description",
        '[itemprop="description"]'
    ),
    "venue": (
        ".eventlist-meta-location",
        ".eventlist-meta-address",
        ".event-location",
        ".venue",
        '[itemprop="location"]'
    ),
}


def get_text(container, choices):
    for selector in choices:
        tag = container.select_one(selector)

        if tag:
            value = (
                tag.get("content")
                or tag.get("datetime")
                or tag.get_text(" ", strip=True)
            )
            if cleaned(value):
                return cleaned(value)

    return None


def extract_container(node, base):
    event = blank()

    for field, selectors in SELECTORS.items():
        put(event, field, get_text(node, selectors), "html")

    dates = node.select("time.event-date")

    if not dates:
        dates = node.select('[itemprop="startDate"], time[datetime]')

    if dates:
        put(
            event,
            "start_date",
            dates[0].get("datetime")
            or dates[0].get("content")
            or dates[0].get_text(),
            "html"
        )

        if len(dates) > 1:
            put(
                event,
                "end_date",
                dates[1].get("datetime")
                or dates[1].get("content")
                or dates[1].get_text(),
                "html"
            )

    start_time, end_time = get_event_times(node)
    put(event, "start_time", start_time, "html")
    put(event, "end_time", end_time, "html")

    anchor = node.select_one(
        ".eventlist-title-link[href], "
        ".event-title a[href], "
        "h1 a[href], h2 a[href], h3 a[href]"
    )

    if anchor:
        put(
            event,
            "event_url",
            absolute(anchor.get("href"), base),
            "html"
        )

    image = node.select_one("img")

    if image:
        put(
            event,
            "image_url",
            absolute(
                image.get("data-src")
                or image.get("src")
                or image.get("data-image"),
                base
            ),
            "html"
        )

    for property_name, field in (
        ("streetAddress", "street_address"),
        ("addressLocality", "city"),
        ("addressRegion", "state"),
        ("postalCode", "postal_code")
    ):
        tag = node.select_one(f'[itemprop="{property_name}"]')

        if tag:
            put(
                event,
                field,
                tag.get("content")
                or tag.get_text(" ", strip=True),
                "microdata"
            )

    return event


def extract_html(soup, base):
    best = []

    for selector in CONTAINERS:
        nodes = soup.select(selector)

        if nodes:
            events = [
                extract_container(node, base)
                for node in nodes
            ]

            events = [
                e for e in events
                if e["title"] and (e["start_date"] or e["event_url"])
            ]

            if len(events) > len(best):
                best = events

    return best


def generic_title(node):
    for selector in (
        "[itemprop='name']",
        "h2", "h3", "h4", "h1",
        "a[href][aria-label]",
        "a[href]"
    ):
        for tag in node.select(selector)[:8]:
            value = cleaned(
                tag.get("aria-label")
                or tag.get_text(" ", strip=True)
            )

            if value and 4 <= len(value) <= 125:
                if not DATE_PATTERN.fullmatch(value):
                    if value.lower() not in (
                        "read more",
                        "details",
                        "buy tickets",
                        "learn more",
                        "register"
                    ):
                        return value, tag

    return None, None


def generic_date(node):
    # Check explicitly marked dates first.
    for tag in node.select(
        "time[datetime], "
        "[itemprop='startDate'], "
        "[class*='date'], "
        "[class*='Date']"
    )[:16]:
        for value in (
            tag.get("datetime"),
            tag.get("content"),
            tag.get_text(" ", strip=True)
        ):
            date = parse_date(value)

            if date:
                return date

    # Then check short text fragments.
    for text in node.stripped_strings:
        if len(text) <= 110:
            date = parse_date(text)

            if date:
                return date

    return None


def extract_generic(soup, base, max_candidates=400):
    """Discover compact event blocks without known CSS classes."""

    root = soup.select_one("main") or soup.body or soup

    seeds = root.select(
        "time[datetime], "
        "[itemprop='startDate'], "
        "[class*='date'], "
        "[class*='Date']"
    )

    if not seeds:
        for item in root.find_all(string=True):
            if item.parent and item.parent.name not in (
                "script", "style", "noscript"
            ):
                if len(str(item)) <= 110 and parse_date(str(item)):
                    seeds.append(item.parent)

                if len(seeds) >= max_candidates:
                    break

    candidates = {}

    for seed in seeds[:max_candidates]:
        node = seed if isinstance(seed, Tag) else seed.parent

        for _ in range(5):
            if (
                not isinstance(node, Tag)
                or node is root
                or node.name in ("body", "html")
            ):
                break

            if node.name not in ("article", "li", "section", "div"):
                node = node.parent
                continue

            text = node.get_text(" ", strip=True)

            if len(text) > 2200 or len(text) < 12:
                node = node.parent
                continue

            links = node.select("a[href]")

            if len(links) > 12:
                node = node.parent
                continue

            title, title_tag = generic_title(node)
            date = generic_date(node)

            if title and date and links:
                candidates[id(node)] = (
                    node, title, title_tag, date
                )
                break

            node = node.parent

    found = []

    for node, title, title_tag, date in candidates.values():
        event = blank()

        put(event, "title", title, "generic_dom")
        put(event, "start_date", date, "generic_dom")

        anchor = (
            title_tag
            if title_tag and title_tag.name == "a"
            else (
                title_tag.find("a", href=True)
                if title_tag else None
            )
        )

        if anchor is None and title_tag:
            anchor = title_tag.find_parent("a", href=True)

        if anchor is None:
            anchor = node.select_one("a[href]")

        if anchor:
            put(
                event,
                "event_url",
                absolute(anchor.get("href"), base),
                "generic_dom"
            )

        if not event["event_url"]:
            continue

        img = node.select_one("img")

        if img:
            put(
                event,
                "image_url",
                absolute(
                    img.get("data-src") or img.get("src"),
                    base
                ),
                "generic_dom"
            )

        start, end = get_event_times(node)

        put(event, "start_time", start, "generic_dom")
        put(event, "end_time", end, "generic_dom")

        found.append(event)

    unique = {}

    for event in found:
        unique.setdefault(
            (event["event_url"], event["start_date"]),
            event
        )

    # Require at least two matches for generalized discovery.
    return list(unique.values()) if len(unique) >= 2 else []
