import json
import requests

def summarize_event(event):
    description = event.get("description")

    if not description:
        return None

    prompt = f"""
    Summarize this event in one short sentence of 10 to 15 words.

    Requirements:
    - Focus only on the event's main activity or purpose.
    - Do not include dates, times, or locations.
    - Do not repeat the event title.
    - Avoid unnecessary details and promotional language.
    - Do not invent information.
    - Return only the summary.

    Event title: {event.get("title")}
    Description: {description}
    """

    response = requests.post(
        "http://localhost:11434/api/generate",
        json={
            "model": "gemma3:4b",
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.2}
        },
        timeout=120
    )

    response.raise_for_status()
    return response.json()["response"].strip()


with open("events.json", encoding="utf-8") as f:
    events = json.load(f)

for event in events:
    print("Event title:\n", event["title"])
    print("Summary:\n", summarize_event(event))
    print()