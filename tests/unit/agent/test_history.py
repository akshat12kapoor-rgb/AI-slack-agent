import json

import pytest

from app.agent.history import (
    ConversationTurn,
    estimate_tokens,
    select_recent_turns,
    split_into_turns,
    trim_history,
)


def _user(content: str) -> dict:
    return {"role": "user", "content": content}


def _assistant(content: str) -> dict:
    return {"role": "assistant", "content": content}


def _assistant_call(call_id: str, name: str = "fake_tool") -> dict:
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"id": call_id, "type": "function", "function": {"name": name, "arguments": {}}}],
    }


def _tool_result(call_id: str, content: str = "result", name: str = "fake_tool") -> dict:
    return {"role": "tool", "content": content, "name": name, "tool_call_id": call_id}


def assert_tool_calls_are_paired(messages: list[dict]) -> None:
    """The invariant Groq and Gemini actually enforce: every tool result must
    reference a tool_calls entry from an earlier assistant message, or the whole
    request is rejected with a 400."""
    seen: set[str] = set()
    for message in messages:
        for call in message.get("tool_calls") or []:
            seen.add(call["id"])
        if message.get("role") == "tool":
            assert message["tool_call_id"] in seen, f"orphaned tool result: {message['tool_call_id']}"


# --- turn splitting ---------------------------------------------------------


def test_splits_on_user_messages():
    history = [_user("a"), _assistant("a1"), _user("b"), _assistant("b1")]

    turns = split_into_turns(history)

    assert len(turns) == 2
    assert turns[0].messages == (history[0], history[1])
    assert turns[1].messages == (history[2], history[3])


def test_a_tool_loop_stays_inside_one_turn():
    history = [
        _user("do the thing"),
        _assistant_call("call-1"),
        _tool_result("call-1"),
        _assistant_call("call-2"),
        _tool_result("call-2"),
        _assistant("finished"),
    ]

    turns = split_into_turns(history)

    assert len(turns) == 1
    assert len(turns[0].messages) == 6


def test_messages_before_the_first_user_message_become_their_own_turn():
    history = [_assistant("seeded preamble"), _user("hello"), _assistant("hi")]

    turns = split_into_turns(history)

    assert len(turns) == 2
    assert turns[0].messages == (history[0],)


def test_empty_history_produces_no_turns():
    assert split_into_turns([]) == []


# --- budgeting --------------------------------------------------------------


def test_estimate_tokens_is_deterministic_and_provider_independent():
    assert estimate_tokens("x" * 400) == 100
    assert estimate_tokens("") == 0


def test_select_recent_turns_keeps_newest_and_reports_dropped():
    turns = [ConversationTurn(messages=(_user("x" * 400), _assistant("y" * 400)))for _ in range(5)]

    kept, dropped = select_recent_turns(turns, max_tokens=250)

    assert len(kept) + len(dropped) == 5
    assert kept[-1] is turns[-1]
    assert dropped == turns[: len(dropped)]


def test_newest_turn_is_kept_even_when_it_alone_exceeds_the_budget():
    turns = split_into_turns([_user("old"), _assistant("old"), _user("x" * 100_000)])

    kept, dropped = select_recent_turns(turns, max_tokens=10)

    assert len(kept) == 1
    assert kept[0].messages[0]["content"] == "x" * 100_000
    assert len(dropped) == 1


def test_zero_budget_disables_trimming():
    history = [_user("x" * 5000), _assistant("y" * 5000)] * 10

    assert trim_history(history, max_tokens=0) == history


def test_short_history_is_returned_unchanged():
    history = [_user("hi"), _assistant("hello")]

    assert trim_history(history, max_tokens=3000) == history


# --- truncation happens on turn boundaries ----------------------------------


def test_truncation_never_splits_a_turn():
    history: list[dict] = []
    for i in range(20):
        history.extend([_user(f"q{i}" + "x" * 300), _assistant_call(f"call-{i}"), _tool_result(f"call-{i}"), _assistant(f"a{i}")])

    trimmed = trim_history(history, max_tokens=400)

    # Whatever survived must be a whole number of intact turns.
    assert trimmed
    assert trimmed[0]["role"] == "user"
    for turn in split_into_turns(trimmed):
        assert turn.messages[0]["role"] == "user"
        assert len(turn.messages) == 4


def test_trimmed_history_is_always_a_contiguous_suffix():
    history: list[dict] = []
    for i in range(15):
        history.extend([_user(f"q{i}" + "y" * 200), _assistant(f"a{i}")])

    trimmed = trim_history(history, max_tokens=300)

    assert trimmed == history[-len(trimmed) :]


# --- provider compatibility -------------------------------------------------


@pytest.mark.parametrize("budget", [10, 50, 100, 300, 1000, 5000, 50_000])
def test_tool_call_pairing_survives_every_budget(budget):
    # A long conversation mixing plain turns, single tool loops, and multi-tool
    # loops -- the shapes CoreAgent actually persists.
    history: list[dict] = []
    for i in range(25):
        history.append(_user(f"question {i}" + "z" * 100))
        if i % 3 == 0:
            history.append(_assistant(f"plain answer {i}"))
        elif i % 3 == 1:
            history.extend([_assistant_call(f"c{i}a"), _tool_result(f"c{i}a", "r" * 150), _assistant(f"a{i}")])
        else:
            history.extend(
                [
                    _assistant_call(f"c{i}a"),
                    _tool_result(f"c{i}a", "r" * 150),
                    _assistant_call(f"c{i}b"),
                    _tool_result(f"c{i}b", "r" * 150),
                    _assistant(f"a{i}"),
                ]
            )

    trimmed = trim_history(history, max_tokens=budget)

    assert_tool_calls_are_paired(trimmed)
    assert trimmed, "trimming must never return an empty history"


def test_approval_flow_messages_stay_with_their_turn():
    # resolve_confirmation() appends the tool call, its result, and the final
    # assistant reply with NO new user message -- they belong to the turn that
    # requested the approval, and must never be separated from it.
    history = [
        _user("delete my 3pm meeting"),
        _assistant_call("call-approve"),
        _tool_result("call-approve", '{"deleted": true}'),
        _assistant("Done, deleted."),
    ]

    for budget in (5, 50, 500, 5000):
        trimmed = trim_history(history, max_tokens=budget)
        assert_tool_calls_are_paired(trimmed)
        assert len(trimmed) == 4, "an approval exchange must stay intact"


def test_provider_metadata_on_tool_calls_is_preserved():
    # Gemini thinking models require extra_content echoed back verbatim.
    call = _assistant_call("call-1")
    call["tool_calls"][0]["extra_content"] = {"google": {"thought_signature": "abc"}}
    history = [_user("hi"), call, _tool_result("call-1"), _assistant("done")]

    trimmed = trim_history(history, max_tokens=5000)

    assert trimmed[1]["tool_calls"][0]["extra_content"] == {"google": {"thought_signature": "abc"}}


# --- the measured bottleneck ------------------------------------------------


def test_trimming_brings_a_realistic_long_conversation_under_budget():
    # Mirrors the live failure: a long Slack thread whose full history reached
    # ~20k tokens per request and started 429ing on Gemini.
    history: list[dict] = []
    for i in range(50):
        history.append(_user(f"question {i} " + "x" * 300))
        history.append(_assistant(f"answer {i} " + "y" * 400))

    full_tokens = estimate_tokens(json.dumps(history))
    trimmed = trim_history(history, max_tokens=3000)
    trimmed_tokens = estimate_tokens(json.dumps(trimmed))

    assert full_tokens > 8000
    assert trimmed_tokens <= 3000 + estimate_tokens(json.dumps(list(split_into_turns(history)[-1].messages)))
    assert trimmed_tokens < full_tokens / 2
