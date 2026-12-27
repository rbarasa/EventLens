from extraction.tags import extract_tags


def test_age_restriction():
    event = {"description": "This event is open to ages 21 and older."}

    assert "21+" in extract_tags(event)


def test_free_admission():
    event = {"description": "Admission is free."}

    assert "Free admission" in extract_tags(event)


def test_negated_registration():
    event = {"description": "No registration required."}

    assert "Registration required" not in extract_tags(event)


def test_conditional_free_admission():
    event = {"description": "Free admission for children under five."}

    assert "Free admission" not in extract_tags(event)


def test_multiple_tags():
    event = {"title": "Mosaic Workshop", "description": "Beginners welcome."}

    tags = extract_tags(event)

    assert "Workshop" in tags
    assert "Beginners welcome" in tags


def test_no_supported_tags():
    event = {"title": "Community Gathering", "description": "Join your neighbors."}

    assert extract_tags(event) == []
