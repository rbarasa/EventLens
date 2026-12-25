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


def validate_summary(summary):
    """Return editorial warnings without changing or regenerating text."""
    if not summary or not summary.strip():
        return ["Summary is empty"]

    issues = []
    word_count = len(summary.split())
    if not 8 <= word_count <= 15:
        issues.append(f"Expected approximately 8 to 15 words, got {word_count}")

    for phrase in RELATIVE_TIMES:
        if re.search(rf"\b{re.escape(phrase)}\b", summary, flags=re.IGNORECASE):
            issues.append(f"Relative time reference: {phrase}")

    if "[" in summary or "]" in summary:
        issues.append("Possible placeholder text")

    return issues