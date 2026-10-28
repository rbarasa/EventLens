"""EventLens command line entry point. Run: python main.py URL --enrich"""
import argparse
import json
import logging
from pathlib import Path
import requests
from bs4 import BeautifulSoup
from scraper import fetch, extract_page, LOG

def main():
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
