
"""Parse schema.org Event records from JSON LD."""
import json
from extraction.event import blank, put, absolute
from extraction.datetime_parser import split_schema_datetime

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

def extract_embedded_datetimes(soup, expected_url=None):
    """Find explicit event timestamps in embedded application data."""
    import re

    html = str(soup)

    pattern = re.compile(
        r'"startDate"\s*:\s*"([^"]+)"'
        r'.{0,1500}?'
        r'"endDate"\s*:\s*"([^"]+)"',
        re.DOTALL
    )

    candidates = []

    for match in pattern.finditer(html):
        start_date, start_time = split_schema_datetime(match.group(1))
        end_date, end_time = split_schema_datetime(match.group(2))

        if start_time and end_time:
            candidates.append({
                "start_date": start_date,
                "start_time": start_time,
                "end_date": end_date,
                "end_time": end_time
            })

    # Multiple distinct schedules are ambiguous.
    unique = {
        (
            item["start_date"],
            item["start_time"],
            item["end_date"],
            item["end_time"]
        )
        for item in candidates
    }

    if len(unique) != 1:
        return {}

    return candidates[0]