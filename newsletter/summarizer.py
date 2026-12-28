"""Generate concise newsletter summaries from extracted event descriptions."""
import time
import json
from pathlib import Path
import os
from dotenv import load_dotenv
load_dotenv()

import requests

from newsletter.formatter import format_events, clean_event_title
from newsletter.validator import clean_relative_times, validate_summary

OLLAMA_MODE = os.getenv("OLLAMA_MODE", "local").lower()

if OLLAMA_MODE == "cloud":
    MODEL = "gemma4"
    OLLAMA_URL = "https://ollama.com/api/generate"
elif OLLAMA_MODE == "local":
    MODEL = "gemma4:12b"
    OLLAMA_URL = "http://localhost:11434/api/generate"
else:
    raise ValueError("Invalid Ollama mode.")

OLLAMA_API_KEY = os.getenv("OLLAMA_API_KEY")
print(f"Ollama mode: {OLLAMA_MODE}", flush=True)
print(f"Ollama model: {MODEL}", flush=True)
print(f"Ollama endpoint: {OLLAMA_URL}", flush=True)
print(f"API key present: {bool(OLLAMA_API_KEY)}", flush=True)

EVENTS_PATH = Path(__file__).resolve().parent.parent / "events.json"


def summarize_event(event):
    """Generate one description-based summary, or None if no description exists."""
    description = (event.get("description") or "").strip()
    if not description:
        return None

    prompt = f"""Write one concise, engaging sentence for a local events newsletter.

    Event title: {event.get("title") or ""}
    Event venue: {event.get("venue") or ""}
    Event description: {description}

    Summarize the main activity using the event description as your source.
    Identify the most distinctive information about this event that isn't already
    conveyed by its title, venue, date, or time, and summarize it concisely.
    Preserve the meaning and context of the description without adding unsupported
    details or assumptions. The event heading already displays the venue,
    location, date, and time. Do not mention these details in the summary.

    Use natural, conversational language in the present tense.
    Aim for 8 to 15 words, prioritizing accuracy and readability.
    Return only the sentence.
    """

    headers = {"Content-Type": "application/json"}

    if OLLAMA_MODE == "cloud":
        if not OLLAMA_API_KEY:
            raise RuntimeError("Ollama API key is missing.")

        headers["Authorization"] = f"Bearer {OLLAMA_API_KEY}"

    response = requests.post(
        OLLAMA_URL,
        headers=headers,
        json={
            "model": MODEL,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "options": {"temperature": 0.2},
        },
        timeout=300,
    )

    response.raise_for_status()
    return response.json()["response"].strip() or None


def main():
    start = time.perf_counter()

    print("\nLoading event data...", flush=True)

    with EVENTS_PATH.open(encoding="utf-8") as file:
        events = json.load(file)

    print(f"Loaded {len(events)} events.", flush=True)
    
    print(f"\nInference mode: {OLLAMA_MODE}")
    print(f"Model: {MODEL}")
    
    print("\nGenerating summaries...", flush=True)

    for i, event in enumerate(events, start=1):
        print(
            f"  [{i}/{len(events)}] {event.get('title', 'Untitled event')}", flush=True
        )

        # Clean title of event
        event["generated_title"] = clean_event_title(event)

        summary = summarize_event(event)
        event["summary"] = clean_relative_times(summary) if summary else None

    print("\nValidating summaries...", flush=True)

    for event in events:
        if event["summary"]:
            issues = validate_summary(event["summary"])

            if issues:
                print(f"\n  Summary review: {event.get('title', 'Untitled event')}")
                for issue in issues:
                    print(f"    {issue}")

    print("\nFormatting newsletter...", flush=True)
    print()
    print(format_events(events))

    elapsed = time.perf_counter() - start

    print(f"\nCompleted in {elapsed:.2f} seconds ({elapsed / 60:.1f} minutes).")


if __name__ == "__main__":
    main()
