from newsletter.formatter import format_location


def test_removes_trailing_preposition():
    event = {
        "venue": "Northampton Center for the Arts at",
    }

    assert format_location(event) == "Northampton Center for the Arts"


def test_preserves_valid_venue():
    event = {
        "venue": "The Drake",
    }

    assert format_location(event) == "The Drake"


def test_missing_venue():
    event = {
        "venue": None,
    }

    assert format_location(event) is None
