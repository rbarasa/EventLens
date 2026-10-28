"""EventLens: extract events from listing pages and optionally enrich detail pages.

Install: pip install requests beautifulsoup4
Usage: python page_extractor.py https://www.theblocknm.com/events --output events.json
Offline: python page_extractor.py --html saved.html --url https://example.com/events
"""
import argparse
from datetime import datetime
from html import unescape
import json
import logging
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse, urldefrag

import requests
from bs4 import BeautifulSoup

LOG = logging.getLogger("eventlens")
FIELDS = ("title", "description", "start_date", "end_date", "start_time", "end_time",
          "venue", "street_address", "city", "state", "postal_code", "latitude",
          "longitude", "image_url", "event_url")
CONTAINERS = (".eventlist-event", ".event-card", ".event-item", ".event-listing",
              ".calendar-event", "article.event", "li.event", '[itemtype$="/Event"]')
SELECTORS = {
    "title": (".eventlist-title-link", ".event-title", '[itemprop="name"]', "h1", "h2", "h3"),
    "description": (".eventlist-description", ".event-description", '[itemprop="description"]'),
    "venue": (".eventlist-meta-location", ".eventlist-meta-address", ".event-location", ".venue", '[itemprop="location"]'),
}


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


def types(node):
    value = node.get("@type", [])
    return {x.rsplit("/", 1)[-1] for x in ([value] if isinstance(value, str) else value) if isinstance(x, str)}


def json_nodes(data):
    if isinstance(data, list):
        for item in data:
            yield from json_nodes(item)
    elif isinstance(data, dict):
        yield data
        for key in ("@graph", "itemListElement", "item"):
            if key in data:
                yield from json_nodes(data[key])


def as_dict(value):
    if isinstance(value, list):
        value = next((x for x in value if isinstance(x, dict)), {})
    return value if isinstance(value, dict) else {}


def image_value(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return image_value(value[0]) if value else None
    if isinstance(value, dict):
        return value.get("url") or value.get("contentUrl")
    return None


def split_schema_datetime(value):
    """Split ISO date or timestamp, retaining the published wall clock time.

    A date-only value has no time; do not invent one.
    """
    if not isinstance(value, str) or not value.strip():
        return value, None
    value = value.strip()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value, None
    if "T" not in value and " " not in value:
        return parsed.date().isoformat(), None
    return parsed.date().isoformat(), parsed.strftime("%I:%M %p").lstrip("0")


def event_from_schema(item, base):
    event = blank()
    location = as_dict(item.get("location"))
    address = location.get("address", {})
    if isinstance(address, str):
        address = {"streetAddress": address}
    address = as_dict(address)
    geo = as_dict(location.get("geo"))
    start_date, start_time = split_schema_datetime(item.get("startDate"))
    end_date, end_time = split_schema_datetime(item.get("endDate"))
    values = {
        "title": item.get("name"), "description": item.get("description"),
        "start_date": start_date, "end_date": end_date,
        "start_time": start_time, "end_time": end_time,
        "venue": location.get("name"), "street_address": address.get("streetAddress"),
        "city": address.get("addressLocality"), "state": address.get("addressRegion"),
        "postal_code": address.get("postalCode"), "latitude": geo.get("latitude"),
        "longitude": geo.get("longitude"), "image_url": absolute(image_value(item.get("image")), base),
        "event_url": absolute(item.get("url") or item.get("@id"), base),
    }
    for field, value in values.items():
        put(event, field, value, "json_ld")
    return event


def extract_json_ld(soup, base):
    results = []
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.string or script.get_text())
        except (ValueError, TypeError):
            continue
        for node in json_nodes(data):
            if "Event" in types(node):
                results.append(event_from_schema(node, base))
    return results


def get_text(container, choices):
    for selector in choices:
        tag = container.select_one(selector)
        if tag:
            value = tag.get("content") or tag.get("datetime") or tag.get_text(" ", strip=True)
            if cleaned(value):
                return cleaned(value)
    return None


def get_event_times(node):
    """Read event times from semantic tags and common event metadata containers."""
    tags = node.select(
        "time.event-time-localized, "
        ".event-time-localized-start, .event-time-localized-end, "
        "[itemprop=startTime], [itemprop=endTime]"
    )
    values = []
    for tag in tags:
        value = tag.get("content") or tag.get_text(" ", strip=True)
        if value and value not in values:
            values.append(value)
    if values:
        return values[0], values[1] if len(values) > 1 else None

    # Some event sites display plain text such as '7:00 PM - 8:00 PM'.
    for tag in node.select(".eventlist-meta-time, .event-time, .event-times, [class*=time-range]"):
        text = tag.get_text(" ", strip=True).replace("\u202f", " ").replace("\xa0", " ")
        matches = re.findall(r"\b(?:0?[1-9]|1[0-2]):[0-5]\d\s*[AP]M\b|\b(?:[01]?\d|2[0-3]):[0-5]\d\b", text, flags=re.I)
        if matches:
            return matches[0], matches[1] if len(matches) > 1 else None
    return None, None


def extract_container(node, base):
    event = blank()
    for field, selectors in SELECTORS.items():
        put(event, field, get_text(node, selectors), "html")
    dates = node.select("time.event-date")
    if not dates:
        dates = node.select('[itemprop="startDate"], time[datetime]')
    if dates:
        put(event, "start_date", dates[0].get("datetime") or dates[0].get("content") or dates[0].get_text(), "html")
        if len(dates) > 1:
            put(event, "end_date", dates[1].get("datetime") or dates[1].get("content") or dates[1].get_text(), "html")
    start_time, end_time = get_event_times(node)
    put(event, "start_time", start_time, "html")
    put(event, "end_time", end_time, "html")
    anchor = node.select_one(".eventlist-title-link[href], .event-title a[href], h1 a[href], h2 a[href], h3 a[href]")
    if anchor:
        put(event, "event_url", absolute(anchor.get("href"), base), "html")
    image = node.select_one("img")
    if image:
        put(event, "image_url", absolute(image.get("data-src") or image.get("src") or image.get("data-image"), base), "html")
    for property_name, field in (("streetAddress", "street_address"), ("addressLocality", "city"),
                                 ("addressRegion", "state"), ("postalCode", "postal_code")):
        tag = node.select_one(f'[itemprop="{property_name}"]')
        if tag:
            put(event, field, tag.get("content") or tag.get_text(" ", strip=True), "microdata")
    return event


def extract_html(soup, base):
    best = []
    for selector in CONTAINERS:
        nodes = soup.select(selector)
        if nodes:
            events = [extract_container(node, base) for node in nodes]
            events = [e for e in events if e["title"] and (e["start_date"] or e["event_url"])]
            if len(events) > len(best):
                best = events
    return best


# Generalized fallback: discover repeated event-like blocks from dates and titles.
# This intentionally favors precision over finding every possible event.
MONTHS = ("january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december")
DATE_PATTERN = re.compile(
    r"\b(?:20\d{2}[-/]\d{1,2}[-/]\d{1,2}|"
    r"(?:" + "|".join(MONTHS) + r")\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+20\d{2})?)\b",
    re.I,
)


def parse_date(value):
    """Only return unambiguous ISO dates; never guess the year."""
    from datetime import datetime
    value = cleaned(value)
    if not value:
        return None
    match = DATE_PATTERN.search(value)
    if not match:
        return None
    raw = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", match.group(0), flags=re.I)
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%B %d, %Y", "%B %d %Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def generic_title(node):
    for selector in ("[itemprop='name']", "h2", "h3", "h4", "h1",
                     "a[href][aria-label]", "a[href]"):
        for tag in node.select(selector)[:8]:
            value = cleaned(tag.get('aria-label') or tag.get_text(' ', strip=True))
            if value and 4 <= len(value) <= 125 and not DATE_PATTERN.fullmatch(value):
                if value.lower() not in ('read more', 'details', 'buy tickets', 'learn more', 'register'):
                    return value, tag
    return None, None


def generic_date(node):
    # Start with explicitly marked dates, then check short text fragments.
    for tag in node.select("time[datetime], [itemprop='startDate'], [class*='date'], [class*='Date']")[:16]:
        for value in (tag.get('datetime'), tag.get('content'), tag.get_text(' ', strip=True)):
            date = parse_date(value)
            if date:
                return date
    for text in node.stripped_strings:
        if len(text) <= 110:
            date = parse_date(text)
            if date:
                return date
    return None


def extract_generic(soup, base, max_candidates=400):
    """Locate compact blocks with dates + headings + links, without site CSS classes.

    Only use this when known container extraction yielded no useful records.
    It is a best-effort heuristic, not a universal event detector.
    """
    from bs4 import Tag
    root = soup.select_one('main') or soup.body or soup
    seeds = root.select("time[datetime], [itemprop='startDate'], [class*='date'], [class*='Date']")
    # If the page has no semantic date elements, use short text nodes as anchors.
    if not seeds:
        for item in root.find_all(string=True):
            if item.parent and item.parent.name not in ('script', 'style', 'noscript'):
                if len(str(item)) <= 110 and parse_date(str(item)):
                    seeds.append(item.parent)
                if len(seeds) >= max_candidates:
                    break
    candidates = {}
    for seed in seeds[:max_candidates]:
        node = seed if isinstance(seed, Tag) else seed.parent
        for _ in range(5):
            if not isinstance(node, Tag) or node is root or node.name in ('body', 'html'):
                break
            if node.name not in ('article', 'li', 'section', 'div'):
                node = node.parent
                continue
            text = node.get_text(' ', strip=True)
            if len(text) > 2200 or len(text) < 12:
                node = node.parent
                continue
            links = node.select('a[href]')
            if len(links) > 12:
                node = node.parent
                continue
            title, title_tag = generic_title(node)
            date = generic_date(node)
            if title and date and links:
                # Minimize the candidate: smallest qualifying ancestor per seed.
                candidates[id(node)] = (node, title, title_tag, date)
                break
            node = node.parent
    found = []
    for node, title, title_tag, date in candidates.values():
        event = blank()
        put(event, 'title', title, 'generic_dom')
        put(event, 'start_date', date, 'generic_dom')
        anchor = title_tag if title_tag and title_tag.name == 'a' else (
            title_tag.find('a', href=True) if title_tag else None)
        if anchor is None and title_tag:
            anchor = title_tag.find_parent('a', href=True)
        if anchor is None:
            anchor = node.select_one('a[href]')
        if anchor:
            put(event, 'event_url', absolute(anchor.get('href'), base), 'generic_dom')
        if not event['event_url']:
            continue
        img = node.select_one('img')
        if img:
            put(event, 'image_url', absolute(img.get('data-src') or img.get('src'), base), 'generic_dom')
        st, en = get_event_times(node)
        put(event, 'start_time', st, 'generic_dom')
        put(event, 'end_time', en, 'generic_dom')
        found.append(event)
    # Remove candidates nested inside other selected containers and duplicate URLs.
    unique = {}
    for event in found:
        unique.setdefault((event['event_url'], event['start_date']), event)
    # A single generic match could just be a news article with a publication date.
    # Require multiple candidates to avoid falsely claiming arbitrary pages have events.
    return list(unique.values()) if len(unique) >= 2 else []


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


def fetch(session, url, timeout=20):
    response = session.get(url, timeout=timeout)
    response.raise_for_status()
    return BeautifulSoup(response.text, "html.parser")


def extract_html_time_range(soup):
    pattern = re.compile(
        r"(\d{1,2}(?::\d{2})?\s*[AP]M)"
        r"\s*[-–—]\s*"
        r"(\d{1,2}(?::\d{2})?\s*[AP]M)",
        re.IGNORECASE
    )

    for tag in soup.select("time"):
        text = tag.get_text(" ", strip=True)
        match = pattern.search(text)

        if match:
            def normalize(value):
                value = re.sub(r"\s+", "", value.upper())

                return datetime.strptime(
                    value, "%I:%M%p"
                    if ":" in value else "%I%p"
                ).strftime("%I:%M %p").lstrip("0")

            return {
                "start_time": normalize(match.group(1)),
                "end_time": normalize(match.group(2))
            }

    return {}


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="?", default="https://www.theblocknm.com/events")
    parser.add_argument("--url", dest="base_url", help="Original URL when using --html")
    parser.add_argument("--html", type=Path, help="Read an existing HTML file instead of fetching")
    parser.add_argument("--enrich", action="store_true", help="Visit event pages for missing fields")
    parser.add_argument("--max-details", type=int, default=50)
    parser.add_argument("--output", type=Path, default=Path("events.json"))
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--save-html", type=Path, help="Save fetched HTML for debugging")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO)
    base = args.base_url or args.url
    session = requests.Session()
    session.headers.update({"User-Agent": "EventLens/1.0 (event discovery; respectful crawling)"})
    try:
        if args.html:
            soup = BeautifulSoup(args.html.read_text(encoding="utf-8"), "html.parser")
        else:
            soup = fetch(session, base)
        if args.save_html:
            args.save_html.write_text(str(soup), encoding="utf-8")
        if args.debug:
            LOG.debug("Page title: %s", soup.title.get_text(' ', strip=True) if soup.title else '(none)')
            LOG.debug("HTML size: %s characters", len(str(soup)))
        events = extract_page(soup, base, session, args.enrich, args.max_details)
    except (OSError, requests.RequestException) as exc:
        parser.exit(1, f"Unable to load input: {exc}\n")
    args.output.write_text(json.dumps(events, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Found {len(events)} events; saved to {args.output}")
    for i, event in enumerate(events[:5], 1):
        missing = [name for name in ("venue", "street_address", "start_date","start_time", "end_time") if event[name] is None]
        print(f"{i}. {event['title']} | {event['start_date']} | missing: {', '.join(missing) or 'none'}")


if __name__ == "__main__":
    main()