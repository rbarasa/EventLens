"""Canonical EventLens event records and safe merging."""
import re
from html import unescape
from urllib.parse import urljoin, urlparse, urldefrag
from bs4 import BeautifulSoup

FIELDS = ("title", "description", "start_date", "end_date", "start_time", "end_time",
          "venue", "street_address", "city", "state", "postal_code", "latitude",
          "longitude", "image_url", "event_url")

def blank():
    return {key: None for key in FIELDS} | {"field_sources": {}}

def cleaned(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = re.sub(r"\s+", " ", unescape(value)).strip()
        return value or None
    return value

def absolute(url, base):
    if not isinstance(url, str) or not url.strip():
        return None
    result = urldefrag(urljoin(base, url.strip()))[0]
    return result if urlparse(result).scheme in ("http", "https") else None

def put(event, key, value, source):
    if key not in FIELDS:
        return
    if key in ("event_url", "image_url"):
        value = value.strip() if isinstance(value, str) else value
    elif key == "description" and isinstance(value, str):
        if "<" in value and ">" in value:
            soup = BeautifulSoup(value, "html.parser")

            # Remove scripts and styles
            for tag in soup(["script", "style"]):
                tag.decompose()

            # Preserve paragraph and line boundaries
            for tag in soup.select("br, p, div, li"):
                if tag.name == "br":
                    tag.replace_with("\n")
                else:
                    tag.append("\n")

            value = soup.get_text(separator=" ", strip=False)

        # Add a period where a line ends without punctuation
        value = re.sub(
            r"([^\s.!?;:])\s*\n\s*",
            r"\1. ",
            value
        )

        # Remove remaining newlines and excessive whitespace
        value = cleaned(value)
    else:
        value = cleaned(value)
    if value is not None and event[key] is None:
        event[key] = value
        event["field_sources"][key] = source

def combine(destination, incoming):
    for field in FIELDS:
        put(destination, field, incoming.get(field), incoming.get("field_sources", {}).get(field, "unknown"))
    return destination

def event_key(event):
    if event["event_url"]:
        return "url:" + event["event_url"].rstrip("/")
    if event["title"] and event["start_date"]:
        return "text:" + event["title"].casefold() + "|" + str(event["start_date"])
    return None

def merge_records(*groups):
    merged = {}
    for group in groups:
        for event in group:
            key = event_key(event)
            if key is None:
                continue
            if key not in merged:
                merged[key] = blank()
            combine(merged[key], event)
    # Bridge JSON LD entries with no URL to HTML entries by title and date.
    values = list(merged.values())
    by_title_date = {}
    for event in values:
        name = event["title"]
        date = str(event["start_date"] or "")[:10]
        if name and date:
            by_title_date.setdefault((name.casefold(), date), []).append(event)
    result = []
    for event in values:
        name, date = event["title"], str(event["start_date"] or "")[:10]
        matches = by_title_date.get((name.casefold(), date), []) if name and date else []
        if len(matches) > 1 and event["event_url"] is None:
            urls = [item for item in matches if item["event_url"]]
            if len(urls) == 1:
                combine(urls[0], event)
                continue
        result.append(event)
    return result

def format_address(event):
    """Format an address without repeating existing location components."""

    street = cleaned(event.get("street_address"))
    city = cleaned(event.get("city"))
    state = cleaned(event.get("state"))
    postal = cleaned(event.get("postal_code"))

    if not street:
        return ", ".join(
            part for part in (city, state, postal) if part
        ) or None

    address = street

    # Remove an already duplicated city and state suffix.
    if city and state:
        suffix = rf",\s*{re.escape(city)},\s*{re.escape(state)}\s*$"

        match = re.search(suffix, address, flags=re.IGNORECASE)

        if match:
            prefix = address[:match.start()]

            has_city = re.search(
                rf"(?<!\w){re.escape(city)}(?!\w)",
                prefix,
                flags=re.IGNORECASE
            )

            has_state = re.search(
                rf"(?<!\w){re.escape(state)}(?!\w)",
                prefix,
                flags=re.IGNORECASE
            )

            if has_city and has_state:
                address = prefix

    # Add only missing location components.
    for component in (city, state, postal):
        if not component:
            continue

        pattern = rf"(?<!\w){re.escape(component)}(?!\w)"

        if not re.search(pattern, address, flags=re.IGNORECASE):
            address += f", {component}"

    return address

def format_event(event):
    """Return only the fields needed for the final JSON output."""

    # Use the venue as a fallback when no street address is available.
    address_data = event.copy()

    if not address_data.get("street_address"):
        address_data["street_address"] = address_data.get("venue")

    address = format_address(address_data)

    return {
        "title": event.get("title"),
        "description": event.get("description"),
        "start_date": event.get("start_date"),
        "end_date": event.get("end_date"),
        "start_time": event.get("start_time"),
        "end_time": event.get("end_time"),
        "venue": event.get("venue"),
        "address": address or None,
        "event_url": event.get("event_url")
    }