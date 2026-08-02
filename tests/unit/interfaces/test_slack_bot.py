import httpx

from app.interfaces.slack.bot import _confirmation_blocks, _describe_failure


def test_confirmation_blocks_includes_summary_text():
    blocks = _confirmation_blocks("conf-123", "Delete a calendar event.")

    section = blocks[0]
    assert section["type"] == "section"
    assert "Delete a calendar event." in section["text"]["text"]


def test_confirmation_blocks_buttons_carry_confirmation_id():
    blocks = _confirmation_blocks("conf-123", "Some summary")

    actions = blocks[1]["elements"]
    assert len(actions) == 2

    approve, reject = actions
    assert approve["action_id"] == "approve_confirmation"
    assert approve["value"] == "conf-123"
    assert reject["action_id"] == "reject_confirmation"
    assert reject["value"] == "conf-123"


def test_describe_failure_distinguishes_an_error_response_from_unreachable():
    # httpx.HTTPStatusError subclasses httpx.HTTPError -- reporting it as
    # "couldn't reach the Core Agent" once sent a real debugging session
    # hunting a network problem when the actual cause was a 500 from an
    # expired OAuth token.
    request = httpx.Request("POST", "http://app:8000/chat")
    response = httpx.Response(500, text="Internal Server Error", request=request)
    exc = httpx.HTTPStatusError("boom", request=request, response=response)

    message = _describe_failure(exc, "handling that message")

    assert "500" in message
    assert "reachable" in message
    assert "couldn't reach" not in message


def test_describe_failure_reports_a_timeout_as_a_timeout():
    exc = httpx.ReadTimeout("timed out", request=httpx.Request("POST", "http://app:8000/chat"))

    message = _describe_failure(exc, "handling that message")

    assert "too long" in message


def test_describe_failure_still_reports_a_genuine_connection_failure():
    exc = httpx.ConnectError("refused", request=httpx.Request("POST", "http://app:8000/chat"))

    message = _describe_failure(exc, "handling that message")

    assert "couldn't reach the Core Agent" in message
