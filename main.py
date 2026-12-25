"""EventLens command line entry point. Run: python main.py URL --enrich"""
import argparse
import json
import logging
from pathlib import Path
import requests
from bs4 import BeautifulSoup
from extraction.scraper import fetch, extract_page, LOG, fetch_rendered
from extraction.event import format_event
from urllib.parse import urlparse
import time

def print_extraction_summary(events, source_url, output_path):
    """Display event counts and completeness of final JSON fields."""

    domain = urlparse(source_url).netloc.removeprefix("www.")
    total = len(events)

    print(f"\nExtracted {total} events from {domain}")
    print(f"Saved to {output_path}\n")

    if not events:
        return

    print("Field completeness:")

    fields = (
        "title",
        "description",
        "start_date",
        "end_date",
        "start_time",
        "end_time",
        "address",
        "event_url",
    )
    for field in fields:
        count = sum(
            1 for event in events
            if event.get(field) is not None
            and event.get(field) != ""
        )

        percentage = 100 * count / total

        print(f"  {field:<14} {count:>3}/{total}  ({percentage:.0f}%)")


def main():
    start_time = time.perf_counter()
    parser = argparse.ArgumentParser(description="EventLens: extract event listings and optionally enrich individual pages.")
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
    print("Input URL:", repr(args.url))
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
        
        if not events:
            print("No events found in initial HTML. Trying browser rendering...")

            rendered_soup = fetch_rendered(base)

            events = extract_page(
                rendered_soup,
                base,
                session=session,
                enrich=args.enrich,
                max_details=args.max_details
            )
    except (OSError, requests.RequestException) as exc:
        parser.exit(1, f"Unable to load input: {exc}\n")
    formatted_events = [
        format_event(event)
        for event in events
    ]

    args.output.write_text(
        json.dumps(formatted_events, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )
    print_extraction_summary(formatted_events, base, args.output)
    
    elapsed = time.perf_counter() - start_time
    minutes, seconds = divmod(elapsed, 60)

    print(f"\nTotal execution time: {int(minutes)}m {seconds:.2f}s")


if __name__ == "__main__":
    main()
