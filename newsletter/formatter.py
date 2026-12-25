from collections import defaultdict
from datetime import datetime
import re


def format_location(event):
    venue = (event.get("venue") or "").strip()
    address = (event.get("address") or "").strip()
    city = (event.get("city") or "").strip()
    state = (event.get("state") or "").strip()

    if not venue:
        return None

    # Remove street addresses appended to venue names
    venue = venue.split(",")[0].strip()

    venue = re.split(
        r"\s+\d+\s+[A-Za-z]",
        venue,
        maxsplit=1,
    )[0].strip()

    venue = re.sub(r"\s+", " ", venue).rstrip(" ,")

    if not venue:
        return None

    # Identify generic location labels
    generic_labels = {
        "event location",
        "location",
        "venue",
        "event venue",
        "address",
        "not specified",
        "to be announced",
        "tba",
        "tbd",
    }

    normalized = venue.lower().strip()

    # Remove known generic labels from the beginning
    for label in generic_labels:
        if normalized == label:
            return None

        if normalized.startswith(label + " "):
            remainder = venue[len(label) :].strip()

            # If the remainder only supplies geographic information,
            # do not treat it as a venue name.
            if (
                not remainder
                or (city and remainder.lower().startswith(city.lower()))
                or (state and remainder.upper() == state.upper())
                or (address and remainder.lower() in address.lower())
            ):
                return None

    # Remove dangling prepositions from venue names
    venue = re.sub(
        r"\s+(?:at|in|on)\s*$",
        "",
        venue,
        flags=re.IGNORECASE,
    ).strip()
    
    return venue


def format_time_range(start_time, end_time):
    if not start_time:
        return ""

    start = datetime.strptime(start_time, "%I:%M %p")

    def format_clock(value):
        hour = value.hour % 12 or 12
        minute = f":{value.minute:02d}" if value.minute else ""
        return f"{hour}{minute}"

    if not end_time:
        return f"{format_clock(start)}{start.strftime('%p')}"

    end = datetime.strptime(end_time, "%I:%M %p")

    if start.strftime("%p") == end.strftime("%p"):
        return (
            f"{format_clock(start)}-"
            f"{format_clock(end)}{end.strftime('%p')}"
        )

    return (
        f"{format_clock(start)}{start.strftime('%p')}-"
        f"{format_clock(end)}{end.strftime('%p')}"
    )


def format_events(events):
    grouped = defaultdict(list)

    for event in events:
        date = event.get("start_date")
        if date:
            grouped[date].append(event)

    output = []

    for date in sorted(grouped):
        formatted_date = datetime.strptime(
            date, "%Y-%m-%d"
        ).strftime("%B %d, %Y").replace(" 0", " ")

        output.append(f"\n{formatted_date}")
        output.append("=" * len(formatted_date))

        daily_events = sorted(
            grouped[date],
            key=lambda event: (
                datetime.strptime(
                    event["start_time"], "%I:%M %p"
                ).time()
                if event.get("start_time")
                else datetime.max.time()
            )
        )

        for event in daily_events:
            title = event.get("generated_title") or event.get("title", "")
            summary = event.get("summary")
            location = format_location(event)
            start_time = event.get("start_time")
            end_time = event.get("end_time")

            time = format_time_range(start_time, end_time)
            start_date = event.get("start_date")
            end_date = event.get("end_date")

            if start_time and end_time and start_date and end_date and end_date > start_date:
                start = datetime.strptime(start_date, "%Y-%m-%d")
                end = datetime.strptime(end_date, "%Y-%m-%d")

                start_label = format_time_range(start_time, None)
                end_label = format_time_range(end_time, None)

                time = (
                    f"{start_label}, {start.strftime('%b')} {start.day} "
                    f"to {end_label}, {end.strftime('%b')} {end.day}"
                )

            heading = title

            # Avoid appending a second location when the title already includes one
            has_title_location = bool(
                re.search(r"\s@\s+\S+", title)
            )

            if location and not has_title_location:
                heading += f" @ {location}"

            if time:
                prefix = "from" if end_time else "at"
                heading += (
                    f", {prefix} {time}"
                    if location else f" {prefix} {time}"
                )

            output.append(f"\n{heading}")

            if summary:
                output.append(summary)

    return "\n".join(output).strip()


def normalize_title_case(title):
    letters = [char for char in title if char.isalpha()]

    if not letters:
        return title

    if all(char.isupper() for char in letters) or all(
        char.islower() for char in letters
    ):
        words = title.lower().split()

        lowercase_words = {
            "a",
            "an",
            "and",
            "as",
            "at",
            "but",
            "by",
            "for",
            "in",
            "nor",
            "of",
            "on",
            "or",
            "the",
            "to",
            "vs",
            "with",
        }

        formatted = []

        for index, word in enumerate(words):
            if index == 0 or index == len(words) - 1:
                formatted.append(
                    re.sub(
                        r"[A-Za-z]+",
                        lambda match: match.group().capitalize(),
                        word,
                        count=1,
                    )
                )
            elif word in lowercase_words:
                formatted.append(word)
            else:
                formatted.append(
                    re.sub(
                        r"[A-Za-z]+",
                        lambda match: match.group().capitalize(),
                        word,
                        count=1,
                    )
                )

        return " ".join(formatted)

    return title


US_STATES = set(
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA "
    "ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK "
    "OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split()
)


def clean_event_title(event):
    title = (event.get("title") or "").strip()
    venue = (event.get("venue") or "").strip()
    city = (event.get("city") or "").strip()

    if not title:
        return title

    # Fix spacing around ampersands
    title = re.sub(r"(?<=\w)&(?=\w)", " & ", title)

    # Remove trailing date and time information
    title = re.sub(
        r":\s*(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)" r"\b.*$",
        "",
        title,
        flags=re.IGNORECASE,
    ).strip()

    # Remove a trailing city and state, even if the city differs
    # from the extracted city
    match = re.search(
        r"(?:\s+in\s+|\s*[-–]\s*)" r"([A-Za-z][A-Za-z .']*?)\s*,?\s+([A-Za-z]{2})\.?$",
        title,
        flags=re.IGNORECASE,
    )

    if match and match.group(2).upper() in US_STATES:
        title = title[: match.start()].strip()

    # Remove city-only suffixes when supported by event metadata
    candidates = {city} if city else set()

    if venue:
        venue_words = venue.split("(")[0].strip().split()
        if venue_words:
            candidates.add(venue_words[-1])

    for candidate in sorted(
        (name for name in candidates if name),
        key=len,
        reverse=True,
    ):
        title = re.sub(
            rf"(?:\s+in\s+|\s*[-–]\s*){re.escape(candidate)}$",
            "",
            title,
            flags=re.IGNORECASE,
        ).strip()

    # Remove trailing locations that appear in the event address
    address = (event.get("address") or "").strip()

    if address:
        match = re.search(r"\s*[-–]\s*([A-Za-z][A-Za-z\s.']*)$", title)

        if match:
            location = match.group(1).strip()

            address_parts = [part.strip().lower() for part in address.split(",")]

            if location.lower() in address_parts:
                title = title[: match.start()].strip()

    # Remove a trailing street address
    title = re.sub(
        r"(?:\s+at\s+|\s*[-–]\s*)"
        r"\d+\s+[\w\s.'-]+"
        r"\b(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr)\.?$",
        "",
        title,
        flags=re.IGNORECASE,
    ).strip()

    # Remove a venue already displayed separately
    if venue:
        venue_name = venue.split("(")[0].strip()

        title = re.sub(
            rf"\s+at\s+{re.escape(venue_name)}(?=\s*!?$)",
            "",
            title,
            flags=re.IGNORECASE,
        ).strip()

    # Remove unwanted punctuation at the end of the title
    title = title.rstrip(" !?.").strip()

    title = normalize_title_case(title)
    
    return title
