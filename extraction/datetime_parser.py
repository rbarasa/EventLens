
"""Parse event dates, timestamps, and HTML time expressions."""

import re
from datetime import datetime
from extraction.event import cleaned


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


def split_schema_datetime(value, timezone=None):
    """Parse an ISO timestamp and convert it to the requested timezone."""

    if not isinstance(value, str) or not value.strip():
        return value, None

    value = value.strip()

    try:
        parsed = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )
    except ValueError:
        return value, None

    if "T" not in value and " " not in value:
        return parsed.date().isoformat(), None

    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone)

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

def parse_schedule_text(text):
    """Extract a schedule with dates separating the start and end times."""
    text = " ".join(text.split())

    # Handle ordinary ranges first.
    start, end = parse_time_text(text)

    if start and end:
        return start, end

    # Some pages repeat the date between the two clock times.
    matches = SINGLE_TIME.findall(text)

    if len(matches) == 2:
        return (
            normalize_time(matches[0]),
            normalize_time(matches[1])
        )

    if len(matches) == 1:
        return normalize_time(matches[0]), None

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
    """Extract event times only from schedule-related HTML."""

    # Existing semantic time elements
    start_tag = node.select_one(
        ".event-time-localized-start, [itemprop='startTime']"
    )
    end_tag = node.select_one(
        ".event-time-localized-end, [itemprop='endTime']"
    )

    if start_tag:
        start = start_tag.get("content") or start_tag.get_text(" ", strip=True)
        end = (
            end_tag.get("content") or end_tag.get_text(" ", strip=True)
            if end_tag else None
        )
        return start, end

    # Explicit schedule containers
    for tag in node.select(
        ".date, .event-date, "
        ".eventlist-meta-time, .event-time, "
        ".event-times, [class*='time-range']"
    ):
        start, end = parse_time_text(
            tag.get_text(" ", strip=True)
        )

        if start:
            return start, end

    # Inspect semantic time elements
    for tag in node.select("time"):
        start, end = parse_time_text(
            tag.get_text(" ", strip=True)
        )

        if start:
            return start, end

    return None, None


def extract_html_time_range(soup):
    """Extract event times from explicit schedule elements."""

    for tag in soup.select("time"):
        text = tag.get_text(" ", strip=True)

        start, end = parse_schedule_text(text)

        if start and end:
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
