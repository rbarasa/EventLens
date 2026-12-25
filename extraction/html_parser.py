"""Recognize event cards in known or unfamiliar HTML layouts."""

import re
from bs4 import Tag

from extraction.event import blank, cleaned, put, absolute
from extraction.datetime_parser import get_event_times, parse_date, DATE_PATTERN, parse_time_text, split_schema_datetime
from urllib.parse import urljoin, urlsplit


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

    dates = node.select(
        "time.event-date, "
        '[itemprop="startDate"], '
        "time[datetime]"
    )

    if dates:
        raw_start = (
            dates[0].get("datetime")
            or dates[0].get("content")
            or dates[0].get_text(" ", strip=True)
        )

        start_date, start_time = split_schema_datetime(raw_start)

        put(event, "start_date", start_date, "html")
        put(event, "start_time", start_time, "html")

        if len(dates) > 1:
            raw_end = (
                dates[1].get("datetime")
                or dates[1].get("content")
                or dates[1].get_text(" ", strip=True)
            )

            end_date, end_time = split_schema_datetime(raw_end)

            put(event, "end_date", end_date, "html")
            put(event, "end_time", end_time, "html")

    # Use the enclosing event card when available.
    card = node.find_parent("li") or node

    # Prefer the visible event schedule.
    schedule = card.select_one(".subHeader .date")

    if schedule:
        start_time, end_time = parse_time_text(
            schedule.get_text(" ", strip=True)
        )
    else:
        start_time, end_time = get_event_times(node)

    put(event, "start_time", start_time, "html")
    put(event, "end_time", end_time, "html")

    anchor = node.select_one(
        ".eventlist-title-link[href], "
        ".event-title a[href], "
        "h1 a[href], h2 a[href], h3 a[href]"
    )

    # Event links may be siblings of nested metadata.
    if anchor is None:
        parent = node.find_parent("li")

        if parent:
            # Avoid associating a link with multiple events.
            event_nodes = parent.select('[itemtype$="/Event"]')

            if len(event_nodes) == 1:
                candidates = parent.select("a[href]")

                detail_links = [
                    link for link in candidates
                    if any(
                        phrase in link.get_text(" ", strip=True).lower()
                        for phrase in (
                            "more details",
                            "event details",
                            "view details"
                        )
                    )
                ]

                if len(detail_links) == 1:
                    anchor = detail_links[0]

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

def extract_fragment_events(soup, base):
    """Extract event cards with dates encoded in their URL fragments."""

    events = []

    for anchor in soup.select("a[href]"):
        href = anchor.get("href", "")
        fragment = urlsplit(href).fragment

        match = re.search(
            r"(\d{4}-\d{2}-\d{2}T\d{2}(?::\d{2})?)",
            fragment
        )

        if not match:
            continue

        title_node = anchor.select_one(
            ".csName, .csOneLine, "
            "[itemprop='name'], h2, h3"
        )

        if not title_node:
            continue

        title = title_node.get_text(" ", strip=True)

        if not title:
            continue

        timestamp = match.group(1)

        # Support timestamps such as 2026-11-08T19
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}", timestamp):
            timestamp += ":00"

        start_date, start_time = split_schema_datetime(timestamp)

        event = blank()

        put(event, "title", title, "fragment_html")
        put(event, "start_date", start_date, "fragment_html")
        put(event, "start_time", start_time, "fragment_html")
        put(event, "event_url", urljoin(base, href), "fragment_html")

        # Main event listing location.
        location = anchor.select_one(".cityVenue")

        if location:
            spans = location.find_all("span", recursive=False)

            parts = [
                span.get_text(" ", strip=True)
                for span in spans
                if span.get_text(" ", strip=True) != "|"
            ]

            if parts:
                put(event, "venue", parts[0], "fragment_html")

            if len(parts) > 1:
                put(event, "city", parts[1], "fragment_html")

        # Featured event location.
        else:
            detail = anchor.select_one(".csDetail")

            if detail:
                children = detail.find_all("div", recursive=False)

                for child in children:
                    if child.select_one(".csName"):
                        continue

                    venue = child.get_text(" ", strip=True)

                    if venue:
                        put(event, "venue", venue, "fragment_html")
                        break

        events.append(event)

    return events


def extract_detail_description(soup):
    # Prefer explicitly identified descriptions
    selectors = (
        '[itemprop="description"]',
        ".event-description",
        ".event-details",
        ".eventDescription",
        '[class*="description"]',
    )

    for selector in selectors:
        element = soup.select_one(selector)

        if element:
            text = element.get_text(" ", strip=True)

            if len(text) >= 30:
                return text

    # Fall back to nearby content in the event's main section
    heading = soup.select_one("h1, h2")

    if not heading:
        return None

    container = heading

    for _ in range(5):
        container = container.parent

        if not container:
            break

        paragraphs = container.find_all("p")

        for paragraph in paragraphs:
            text = paragraph.get_text(" ", strip=True)

            if len(text) >= 50:
                return text

    return None
