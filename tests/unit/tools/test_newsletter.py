from app.tools.gmail.newsletter import extract_unsubscribe_target, is_newsletter


def test_is_newsletter_true_when_list_unsubscribe_present():
    assert is_newsletter({"List-Unsubscribe": "<mailto:unsub@example.com>"}) is True


def test_is_newsletter_true_when_list_id_present():
    assert is_newsletter({"List-Id": "digest.example.com"}) is True


def test_is_newsletter_false_for_ordinary_email():
    assert is_newsletter({"From": "friend@example.com", "Subject": "Hi"}) is False


def test_is_newsletter_is_case_insensitive_on_header_name():
    assert is_newsletter({"list-unsubscribe": "<mailto:unsub@example.com>"}) is True


def test_extract_unsubscribe_target_prefers_url_over_mailto():
    target = extract_unsubscribe_target(
        {
            "List-Unsubscribe": "<mailto:unsub@example.com>, <https://example.com/unsub?id=1>",
        }
    )

    assert target is not None
    assert target.kind == "url"
    assert target.value == "https://example.com/unsub?id=1"


def test_extract_unsubscribe_target_falls_back_to_mailto():
    target = extract_unsubscribe_target({"List-Unsubscribe": "<mailto:unsub@example.com>"})

    assert target is not None
    assert target.kind == "mailto"
    assert target.value == "unsub@example.com"
    assert target.one_click is False


def test_extract_unsubscribe_target_detects_one_click():
    target = extract_unsubscribe_target(
        {
            "List-Unsubscribe": "<https://example.com/unsub?id=1>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        }
    )

    assert target is not None
    assert target.one_click is True


def test_extract_unsubscribe_target_returns_none_when_header_missing():
    assert extract_unsubscribe_target({"From": "friend@example.com"}) is None
