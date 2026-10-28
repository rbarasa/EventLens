
"""Parse event dates, timestamps, and HTML time expressions."""

import re
from datetime import datetime
from event import cleaned


TIME_TOKEN = r"(?:0?[1-9]|1[0-2])(?::[0-5]\d)?\s*[AP]\.?M\.?"

TIME_RANGE = re.compile(
    rf"({TIME_TOKEN})\s*(?:-|–|—|\bto\b)\s*({TIME_TOKEN})",
    re.IGNORECASE
)

SINGLE_TIME = re.compile(
    rf"(?<!\w)({TIME_TOKEN})(?!\w)",
    re.IGNORECASE
)

DATE_CONTEXT = re.compile(
    r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\b"
    r"|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b"
    r"|\b20\d{2}-\d{2}-\d{2}\b",
    re.IGNORECASE
)


def normalize_time(value):
    """Convert a time to a consistent 12-hour format."""
    value = re.sub(r"[\s.]+", "", value.upper())
    fmt = "%I:%M%p" if ":" in value else "%I%p"

    return datetime.strptime(value, fmt).strftime(
        "%I:%M %p"
    ).lstrip("0")


def split_schema_datetime(value):
    """Separate ISO dates and timestamps without inventing times."""
    if not isinstance(value, str) or not value.strip():
        return value, None

    value = value.strip()

    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value, None

    if "T" not in value and " " not in value:
        return parsed.date().isoformat(), None

    return (
        parsed.date().isoformat(),
        parsed.strftime("%I:%M %p").lstrip("0")
    )


def parse_time_text(text):
    """Extract a time range or a single time with date context."""
    text = " ".join(text.split())

    match = TIME_RANGE.search(text)

    if match:
        return (
            normalize_time(match.group(1)),
            normalize_time(match.group(2))
        )

    if DATE_CONTEXT.search(text):
        match = SINGLE_TIME.search(text)

        if match:
            return normalize_time(match.group(1)), None

    return None, None


def extract_times_from_element(node):
    """Extract times from text within an event element."""
    start_only = None

    for text in node.stripped_strings:
        start, end = parse_time_text(text)

        if start and end:
            return start, end

        if start and start_only is None:
            start_only = start

    return start_only, None


def get_event_times(node):
    """Read semantic event times and common time metadata."""
    tags = node.select(
        "time.event-time-localized, "
        ".event-time-localized-start, .event-time-localized-end, "
        "[itemprop='startTime'], [itemprop='endTime']"
    )

    values = []

    for tag in tags:
        value = tag.get("content") or tag.get_text(" ", strip=True)

        if value and value not in values:
            values.append(value)

    if values:
        return values[0], values[1] if len(values) > 1 else None

    for tag in node.select(
        ".eventlist-meta-time, .event-time, .event-times, "
        "[class*='time-range']"
    ):
        start, end = parse_time_text(
            tag.get_text(" ", strip=True)
        )

        if start:
            return start, end

    return extract_times_from_element(node)


def extract_html_time_range(soup):
    """Read times from semantic elements or visible event content."""
    for tag in soup.select(
        "time, [itemprop='startDate'], [itemprop='endDate']"
    ):
        start, end = parse_time_text(
            tag.get_text(" ", strip=True)
        )

        if start:
            return {
                "start_time": start,
                "end_time": end
            }

    main = soup.select_one("main, article")

    if main:
        start, end = extract_times_from_element(main)

        if start:
            return {
                "start_time": start,
                "end_time": end
            }

    return {}


MONTHS = (
    "january", "february", "march", "april",
    "may", "june", "july", "august",
    "september", "october", "november", "december"
)

DATE_PATTERN = re.compile(
    r"\b(?:20\d{2}[-/]\d{1,2}[-/]\d{1,2}|"
    r"(?:" + "|".join(MONTHS) + r")\s+"
    r"\d{1,2}(?:st|nd|rd|th)?"
    r"(?:,?\s+20\d{2})?)\b",
    re.I
)


def parse_date(value):
    """Only return unambiguous ISO dates; never guess the year."""
    value = cleaned(value)

    if not value:
        return None

    match = DATE_PATTERN.search(value)

    if not match:
        return None

    raw = re.sub(
        r"(\d)(st|nd|rd|th)\b",
        r"\1",
        match.group(0),
        flags=re.I
    )

    for fmt in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%B %d, %Y",
        "%B %d %Y"
    ):
        try:
            return datetime.strptime(
                raw, fmt
            ).date().isoformat()

        except ValueError:
            continue

    return None
