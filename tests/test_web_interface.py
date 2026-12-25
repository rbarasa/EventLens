import json
from unittest.mock import patch
from app import create_app
from webapp.pipeline import clean_record, sort_key
from webapp.network import check_url
import pytest

def messages(response):
    return [json.loads(line) for line in response.data.splitlines()]

def test_hosted_demo_and_no_live_access():
    client = create_app().test_client()
    assert client.get("/").status_code == 200
    assert client.post("/api/generate", json={"mode":"live", "urls":["https://www.eventbrite.com"]}).status_code == 403
    response = client.post("/api/generate", json={"mode":"demo"})
    rows = messages(response)
    assert rows[-1]["type"] == "done"
    assert rows[-1]["count"] == 3
    assert rows[-1]["demo"] is True

def test_import_uses_current_formatter_and_validator():
    client = create_app().test_client()
    rows = messages(client.post("/api/generate", json={"mode":"saved","events":[
        {"title":"TEST EVENT", "start_date":"2027-01-01","start_time":"7:00 PM", "end_date":"2027-01-02","end_time":"2:00 AM","venue":"Example Hall","description":"A community gathering."}
    ]}))
    event = next(row["event"] for row in rows if row["type"]=="event")
    assert "Jan 1" in event["display_time"] and "Jan 2" in event["display_time"]
    assert event["summary"] is None
    assert event["review"]

def test_local_model_is_called_without_cli_or_disk():
    client = create_app(local=True).test_client()
    with patch("newsletter.summarizer.summarize_event", return_value="Neighbors gather to share stories and enjoy live music.") as model:
        rows = messages(client.post("/api/generate",json={"mode":"saved","events":[
            {"title":"Music", "description":"Neighbors share stories and live music.", "start_date":"2027-01-01","start_time":"6:00 PM","venue":"Hall"}
        ]}))
    assert model.call_count == 1
    assert next(row["event"] for row in rows if row["type"]=="event")["summary"].startswith("Neighbors")

def test_url_rejection():
    for url in ("http://www.eventbrite.com", "https://localhost", "https://www.eventbrite.com@evil.example", "https://www.eventbrite.com:444"):
        with pytest.raises(ValueError):
            check_url(url, {"www.eventbrite.com"})

def test_invalid_request():
    client = create_app().test_client()
    assert client.post("/api/generate",json={"mode":"saved","events":[1]}).status_code == 400

def test_live_extraction_reuses_uploaded_parser():
    from types import SimpleNamespace
    from webapp.pipeline import extract_source
    html = """<html><head><script type="application/ld+json">
    {"@context":"https://schema.org","@type":"Event","name":"Test Concert",
    "description":"An acoustic set.","startDate":"2027-01-15T19:00:00",
    "endDate":"2027-01-15T21:00:00","url":"https://www.eventbrite.com/e/test",
    "location":{"@type":"Place","name":"Example Hall","address":{"@type":"PostalAddress","streetAddress":"12 Main St","addressLocality":"Amherst","addressRegion":"MA","postalCode":"01002"}}}
    </script></head><body></body></html>"""
    with patch("webapp.pipeline.check_url"), patch("webapp.pipeline.EventSession") as session:
        session.return_value.__enter__.return_value.get.return_value = SimpleNamespace(text=html, url="https://www.eventbrite.com/list")
        rows, warning = extract_source("https://www.eventbrite.com/list", {"www.eventbrite.com"}, False)
    assert warning is None
    assert rows[0]["title"] == "Test Concert"
    assert rows[0]["venue"] == "Example Hall"
    assert rows[0]["description"] == "An acoustic set."
