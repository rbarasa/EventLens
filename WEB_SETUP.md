# EventLens web workspace

An additive Flask interface for the existing EventLens repository. No replacement
of `main.py`, `events.json`, `extraction/`, `newsletter/`, or `evaluation/` is required.
Copy the contents of this archive into your existing project root. Keep your
current dependencies and tests.

## Local setup

From the EventLens repository root:

```sh
python -m pip install -r requirements-web.txt
python app.py
```

Open http://127.0.0.1:5000. Keep your existing Ollama service running with the
model configured in `newsletter/summarizer.py`.

Use Try example to check the interface with fictional example events. Import
event JSON accepts the existing `events.json` (or a previous JSON export). Local
mode generates missing summaries using your existing `summarize_event` function.
Live mode supports up to five websites per run and displays at most 20 unique
events, with explicit warnings if more are found. It uses the existing
`extract_page`, `format_event`, `clean_event_title`, `format_location`,
`format_time_range`, `validate_summary`, and `clean_relative_times` functions.
It never invokes the CLI or overwrites events.json. The local CLI remains the
right path for JavaScript browser extraction. Browser enrichment is intentionally
not enabled in the web adapter, and detail fetching follows the current scraper
implementation (including any existing completeness rules).

To add another trusted website, set the exact allowed hostnames (include any
expected redirect hostnames). Example:

```sh
export EVENTLENS_ALLOWED_HOSTS="www.eventbrite.com,eventbrite.com,www.meetup.com,meetup.com,www.amherstma.gov,amherstma.gov"
python app.py
```

The server binds only to localhost. Do not expose local mode to the internet:
the URL checks are defense in depth, not complete SSRF isolation. No login,
rate limiting, browser isolation, or hosted inference has been implemented.

## Existing website tests

```sh
python -m pytest tests/
```

The added tests use synthetic fixtures and mocked model calls, so Ollama or
network access is not required. They are not factual accuracy tests.

## PythonAnywhere (safe hosted preview)

Upload or clone your existing EventLens repository with these additional files.
Create a virtual environment matching your PythonAnywhere web app Python
version (for example Python 3.12 if available), install your existing requirements
and requirements-web.txt. In the Web tab create an app using Manual configuration
and select the same Python version. Set its virtualenv path and configure WSGI:

```python
import sys
project = "/home/YOUR_USERNAME/EventLens"
if project not in sys.path:
    sys.path.insert(0, project)
from app import app as application
```

Reload the web app and open the assigned domain. The WSGI app defaults to demo
mode: fictional examples and imported JSON are supported, but live scraping
and model calls are disabled. If importing a JSON file without summaries, users
can write summaries manually. Imported data remains request scoped and is not
saved by this app. The browser can export edited results. Hosting logs are governed
by the hosting provider.

Full live deployment needs an independently configured inference endpoint,
outbound network access, authentication and resource quotas, robust URL and
network isolation (including redirects and DNS), and ideally a job queue for
long tasks. PythonAnywhere may buffer streaming progress. Do not enable live mode
by changing the WSGI entry point alone.
