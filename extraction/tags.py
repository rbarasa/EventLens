import re

TAG_PATTERNS = {
    # Age restrictions
    "21+": (
        r"\b21\s*\+\s*(?=$|[.!?,;):]|\bonly\b)"
        r"|\b(?:ages?\s+)?21\s+(?:and|or)\s+(?:older|over|above)\b"
        r"|\bmust be (?:at least )?21\b"
    ),
    "18+": (
        r"\b18\s*\+\s*(?=$|[.!?,;):]|\bonly\b)"
        r"|\b(?:ages?\s+)?18\s+(?:and|or)\s+(?:older|over|above)\b"
        r"|\bmust be (?:at least )?18\b"
    ),
    "All ages": (
        r"\ball ages (?:welcome|admitted)\b"
        r"|\b(?:for|open to) all ages\b"
        r"|\ball ages(?=[.!]|$)"
    ),
    # Admission
    "Free admission": (
        r"\bfree admission\b"
        r"|\badmission is free\b"
        r"|\bfree to attend\b"
        r"|\bfree event\b"
    ),
    # Registration
    "Registration required": (
        r"\bregistration is required\b"
        r"|\bregistration required\b"
        r"|\badvance registration required\b"
    ),
    "Drop in": (r"\bdrop[\s-]in\b" r"|\bno registration required\b"),
    # Accessibility
    "Wheelchair accessible": (r"\bwheelchair[\s-]accessible\b"),
    # Audience
    "Family friendly": (r"\bfamily[\s-]friendly\b"),
    "Beginners welcome": (
        r"\bbeginners welcome\b" r"|\bno (?:prior )?experience (?:required|necessary)\b"
    ),
    # Activities
    "Live music": (r"\blive music\b"),
    "Workshop": (r"\bworkshop\b"),
    "Networking": (r"\bnetworking\b"),
    "Educational": (r"\beducational\b"),
}


def extract_tags(event):
    tags = []

    sources = [
        event.get("title") or "",
        event.get("description") or "",
    ]

    for label, pattern in TAG_PATTERNS.items():
        for text in sources:
            for match in re.finditer(pattern, text, re.IGNORECASE):

                # Avoid matching directly negated statements
                prefix = text[max(0, match.start() - 40) : match.start()]

                if re.search(
                    r"\b(?:not|no|never)\s*$",
                    prefix,
                    re.IGNORECASE,
                ):
                    continue

                # Avoid unqualified free admission tags
                # when the source mentions eligibility conditions
                suffix = text[match.end() : match.end() + 40]

                if label == "Free admission" and re.match(
                    r"\s+(?:for|with|before|until|except)\b",
                    suffix,
                    re.IGNORECASE,
                ):
                    continue

                if label not in tags:
                    tags.append(label)

    return tags
