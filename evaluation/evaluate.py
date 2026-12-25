import json
from pathlib import Path
from collections import defaultdict
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]

GROUND_TRUTH_PATH = ROOT / "evaluation" / "ground_truth.json"
EXTRACTED_PATH = ROOT / "events.json"

FIELDS = (
    "title",
    "description",
    "start_date",
    "end_date",
    "start_time",
    "end_time",
    "venue",
    "address",
)


def normalize(value):
    if value is None:
        return None

    return " ".join(str(value).split()).casefold()


def normalize_url(url):
    parts = urlsplit(url)

    return urlunsplit(
        (
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path.rstrip("/"),
            parts.query,
            "",
        )
    )


def load_json(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def evaluate():
    ground_truth = load_json(GROUND_TRUTH_PATH)
    extracted = load_json(EXTRACTED_PATH)

    extracted_by_url = {
        normalize_url(event["event_url"]): event
        for event in extracted
        if event.get("event_url")
    }

    results = defaultdict(lambda: defaultdict(int))
    errors = []
    matched = 0

    for expected in ground_truth:
        url = expected.get("event_url")

        if not url or url == "https://example.com/event/123":
            continue

        actual = extracted_by_url.get(normalize_url(url))

        if actual is None:
            errors.append(
                {
                    "event": expected.get("title"),
                    "field": "event_url",
                    "issue": "Event not found",
                }
            )
            continue

        matched += 1

        for field in FIELDS:
            # Only evaluate fields that have been manually annotated.
            if field not in expected:
                continue

            expected_value = normalize(expected[field])
            actual_value = normalize(actual.get(field))

            results[field]["evaluated"] += 1

            if actual_value is not None:
                results[field]["populated"] += 1

            if expected_value == actual_value:
                results[field]["correct"] += 1

            elif actual_value is None:
                results[field]["missing"] += 1

            else:
                results[field]["incorrect"] += 1

                errors.append(
                    {
                        "event": expected.get("title"),
                        "field": field,
                        "expected": expected[field],
                        "actual": actual.get(field),
                    }
                )

    print("\nEVENTLENS EXTRACTION EVALUATION")
    print("=" * 65)

    print(f"Ground truth events: {len(ground_truth)}")
    print(f"Matched events:      {matched}")
    print(f"Unmatched events:    {len(ground_truth) - matched}")

    print("\nFIELD RESULTS")
    print("=" * 65)

    print(
        f"{'Field':<15}"
        f"{'Coverage':<12}"
        f"{'Accuracy':<12}"
        f"{'Missing':<10}"
        f"{'Incorrect'}"
    )

    total_correct = 0
    total_evaluated = 0

    for field in FIELDS:
        stats = results[field]
        count = stats["evaluated"]

        if count == 0:
            continue

        coverage = stats["populated"] / count * 100
        accuracy = stats["correct"] / count * 100

        total_correct += stats["correct"]
        total_evaluated += count

        print(
            f"{field:<15}"
            f"{coverage:<12.1f}"
            f"{accuracy:<12.1f}"
            f"{stats['missing']:<10}"
            f"{stats['incorrect']}"
        )

    print("\nOVERALL RESULTS")
    print("=" * 65)

    if total_evaluated:
        accuracy = total_correct / total_evaluated * 100
        print(f"Field accuracy: {accuracy:.2f}%")
        print(f"Correct fields: {total_correct}/{total_evaluated}")
    else:
        print("No verified fields were evaluated.")

    if errors:
        print("\nITEMS REQUIRING REVIEW")
        print("=" * 65)

        for error in errors:
            print(f"\nEvent: {error['event']}")
            print(f"Field: {error['field']}")

            if error.get("issue"):
                print(f"Issue: {error['issue']}")
            else:
                print(f"Expected: {error['expected']}")
                print(f"Actual:   {error['actual']}")


if __name__ == "__main__":
    evaluate()
