"""Canonical EventLens event records and safe merging."""
import re
from html import unescape
from urllib.parse import urljoin, urlparse, urldefrag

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
