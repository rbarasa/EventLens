"""Reuse existing extraction, formatting and summarization without shared files."""
from datetime import datetime
import json
from urllib.parse import urlsplit
from bs4 import BeautifulSoup
from .network import EventSession, check_url
from extraction.tags import extract_tags

MAX_SOURCES = 5
MAX_EVENTS = 20
FIELDS = ("title", "description", "start_date", "end_date", "start_time", "end_time", "venue", "address", "event_url")

def line(kind, **kwargs):
    return json.dumps({"type": kind, **kwargs}, ensure_ascii=False) + "\n"

def demo_events():
    # Fictional example content; not a claim about real scheduled events.
    return [
        dict(title="Community Book Exchange", description="Bring a book to trade and browse donated books. Volunteers organize the exchange.", start_date="2027-01-15", end_date="2027-01-15", start_time="5:00 PM", end_time="7:00 PM", venue="Example Library", address=None, event_url=None, summary="Bring a book to trade and browse donated books."),
        dict(title="Winter Mosaic Workshop", description="Learn to arrange colorful tiles and create a mosaic with provided materials.", start_date="2027-01-16", end_date="2027-01-16", start_time="10:00 AM", end_time="12:00 PM", venue="Example Arts Studio", address=None, event_url=None, summary="Create a colorful mosaic with provided tiles and materials."),
        dict(title="Community Music Evening", description="Local musicians perform acoustic sets.", start_date="2027-01-16", end_date=None, start_time="7:00 PM", end_time=None, venue="Example Community Hall", address=None, event_url=None, summary="Enjoy acoustic sets performed by musicians from the community."),
    ]

def as_text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None

def clean_record(record):
    return {**{key: as_text(record.get(key)) for key in FIELDS},
            "generated_title": as_text(record.get("generated_title")),
            "summary": as_text(record.get("summary"))}

def extract_source(url, hosts, enrich):
    from extraction.scraper import extract_page
    from extraction.event import format_event
    check_url(url, hosts)
    with EventSession(hosts) as session:
        response = session.get(url)
        soup = BeautifulSoup(response.text, "html.parser")
        rows = extract_page(soup, response.url)
        warning = None
        if enrich and rows:
            # The existing browser enrichment path bypasses the bounded HTTP session.
            # Leave that path to the CLI until browser isolation is configured.
            if any(urlsplit(row.get("event_url") or "").fragment.startswith("!/") for row in rows):
                warning = "Browser based detail enrichment is not enabled in this workspace."
            else:
                try:
                    rows = extract_page(
                        soup,
                        response.url,
                        session=session,
                        enrich=True,
                        max_details=MAX_EVENTS
                    )
                except Exception:
                    import logging

                    logging.getLogger(__name__).exception(
                        "Event detail enrichment failed"
                    )

                    warning = (
                        "Additional event details could not be retrieved. "
                        "Showing information from the original listing."
                    )
        if not rows:
            warning = "No events found. This source may require the existing browser based CLI."
        return [format_event(row) for row in rows], warning

def display_fields(event):
    from newsletter.formatter import clean_event_title, format_location, format_time_range
    event["generated_title"] = event.get("generated_title") or clean_event_title(event) or event["title"] or "Untitled event"
    event["display_location"] = format_location(event) or event.get("address") or ""
    start, end = event.get("start_time"), event.get("end_time")
    sd, ed = event.get("start_date"), event.get("end_date")
    try:
        event["display_time"] = format_time_range(start, end)
        if start and end and sd and ed and ed > sd:
            a, b = (datetime.strptime(x, "%Y-%m-%d") for x in (sd, ed))
            # Include the year when the event spans a year boundary.
            da, db = (f"{x:%b} {x.day}" + (f", {x.year}" if a.year != b.year else "") for x in (a,b))
            event["display_time"] = f"{format_time_range(start, None)}, {da} to {format_time_range(end, None)}, {db}"
    except (ValueError, TypeError):
        event["display_time"] = " / ".join(x for x in (start, end) if x)
        event["review"].append("Check the time format.")
    try:
        date = datetime.strptime(sd, "%Y-%m-%d")
        event["display_date"] = f"{date:%B} {date.day}, {date.year}"
    except (ValueError, TypeError):
        event["display_date"] = "Date to verify"
    return event

def sort_key(event):
    try:
        time = datetime.strptime(event.get("start_time") or "", "%I:%M %p").time()
    except ValueError:
        time = datetime.max.time()
    return event.get("start_date") or "9999", time

def run(mode, urls, saved, enrich, summarize, hosts):
    try:
        from newsletter.validator import validate_summary, clean_relative_times
        events = []
        if mode == "demo":
            events = demo_events()
            yield line("progress", message="Loading fictional example events…")
        elif mode == "saved":
            events = saved
            yield line("progress", message="Loading imported events…")
        else:
            for i, url in enumerate(dict.fromkeys(url.strip() for url in urls), 1):
                yield line("progress", message=f"Extracting source {i} of {len(set(urls))}…")
                try:
                    rows, warning = extract_source(url, hosts, enrich)
                    events.extend(rows)
                    if warning:
                        yield line("warning", message=f"Source {i}: {warning}")
                except Exception as exc:
                    import logging
                    logging.getLogger(__name__).warning("Source extraction failed: %s", exc)
                    message = str(exc) if isinstance(exc, ValueError) else "Could not retrieve events from this source. Check the URL and network access."
                    yield line("warning", message=f"Source {i}: {message}")
        unique = {}
        for raw in events:
            event = clean_record(raw)
            key = (event["event_url"], event["start_date"]) if event["event_url"] else (event["title"], event["start_date"], event["start_time"])
            if key not in unique:
                unique[key] = event
            else:
                for field, value in event.items():
                    if not unique[key].get(field) and value:
                        unique[key][field] = value
        if len(unique) > MAX_EVENTS:
            yield line("warning", message=f"Showing the first {MAX_EVENTS} events. Run additional batches for the remainder.")
        events = sorted(list(unique.values())[:MAX_EVENTS], key=sort_key)
        if not events:
            yield line("error", message="No events could be extracted. Try another source or import a saved JSON file.")
            return
        coverage = round(100 * sum(bool(e.get(f)) for e in events for f in FIELDS if f != "event_url") / (len(events) * 8), 1)
        generation_failed = False
        for i, event in enumerate(events, 1):
            event["review"] = []
            event["tags"] = extract_tags(event)
            if mode != "demo":
                if not event.get("summary") and event.get("description") and summarize and not generation_failed:
                    yield line("progress", message=f"Generating summary {i} of {len(events)}…")
                    try:
                        from newsletter.summarizer import summarize_event
                        event["summary"] = as_text(summarize_event(event))
                        if event["summary"]:
                            event["summary"] = clean_relative_times(event["summary"])
                    except Exception as exc:
                        import logging

                        logging.getLogger(__name__).exception(
                            "Summary generation failed: %s", exc
                        )
                        generation_failed = True
                        
                        yield line("warning", message="The summary model could not be reached. Extracted events are still available for editing.")
                if event.get("summary"):
                    event["review"].extend(validate_summary(event["summary"]))
                elif not event.get("description"):
                    event["review"].append("Original description is missing.")
                elif not summarize or generation_failed:
                    event["review"].append("No summary available; add one manually.")
                else:
                    event["review"].append("Model returned no summary.")
                for field, label in (("title","title"), ("start_date","date"), ("start_time","start time"), ("venue","venue")):
                    if not event.get(field):
                        event["review"].append(f"Check missing {label}.")
            display_fields(event)
            yield line("event", event=event, index=i, total=len(events))
        yield line("done", count=len(events), coverage=coverage, demo=(mode=="demo"))
    except Exception:
        import logging
        logging.getLogger(__name__).exception("EventLens pipeline failed")
        yield line("error", message="The pipeline could not finish. Check that the newsletter and extraction packages are installed beside app.py.")
