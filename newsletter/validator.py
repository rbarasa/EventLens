"""Lightweight checks for newsletter summaries (no model calls)."""

import re

RELATIVE_TIMES = (
    "tonight",
    "today",
    "tomorrow",
    "this weekend",
    "this evening",
)


def clean_relative_times(summary):
    """Remove a relative time phrase only when it ends the sentence."""
    if not summary:
        return summary

    return re.sub(
        r"\s+\b(?:tonight|today|tomorrow|this weekend|this evening)\b(?=[.!?]*$)",
        "",
        summary.strip(),
        flags=re.IGNORECASE,
    )


def flag_review_language(summary):
    if not summary:
        return []

    patterns = {
        "Pricing": (
            r"(?<![\w-])free(?![\w-])"
            r"|\bcomplimentary\b"
            r"|\bno charge\b"
            r"|\bat no cost\b"
        ),
        "Event recurrence": (
            r"\b(?:each|every)\s+(?:day|week|month|year)\b"
            r"|\b(?:daily|weekly|monthly|annually)\b"
            r"|\bevery\s+(?:Monday|Tuesday|Wednesday|"
            r"Thursday|Friday|Saturday|Sunday)\b"
        ),
        "Registration requirements": (
            r"\b(?:registration|reservations?) required\b"
            r"|\bno registration required\b"
        ),
        "Included amenities": (
            r"\b(?:materials|food|drinks|refreshments)" r"\s+(?:included|provided)\b"
        ),
        "Guarantee": (r"\bguaranteed\b" r"|\beveryone (?:wins|receives|gets)\b"),
        "Eligibility": (r"\bopen to everyone\b" r"|\bno experience necessary\b"),
        "Superlative claim": (r"\b(?:largest|biggest|first ever)\b"),
    }

    issues = []

    for category, pattern in patterns.items():
        for match in re.finditer(pattern, summary, re.IGNORECASE):
            issues.append(f"Verify {category.lower()}: {match.group()}")

    return issues


def validate_summary(summary):
    """Return editorial warnings without changing or regenerating text."""
    if not summary or not summary.strip():
        return ["Summary is empty"]

    issues = []
    
    for phrase in RELATIVE_TIMES:
        if re.search(rf"\b{re.escape(phrase)}\b", summary, flags=re.IGNORECASE):
            issues.append(f"Relative time reference: {phrase}")

    if "[" in summary or "]" in summary:
        issues.append("Possible placeholder text")

    issues.extend(flag_review_language(summary))

    return issues
