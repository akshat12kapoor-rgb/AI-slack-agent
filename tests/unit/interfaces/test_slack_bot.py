from app.interfaces.slack.bot import _confirmation_blocks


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
