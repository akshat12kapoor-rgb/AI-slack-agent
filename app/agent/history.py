import json
from dataclasses import dataclass

# Deliberately provider-independent: no tokenizer dependency, no per-model
# encoding table, no network call. ~4 characters per token is the standard rough
# figure across the OpenAI-compatible models JARVIS targets, and the budget only
# needs to be approximately right -- it exists to keep requests clear of a
# tokens-per-minute ceiling, not to pack them exactly against it. Being
# deterministic and identical across Ollama/Groq/Gemini matters more here than
# being exact for one of them.
_CHARS_PER_TOKEN = 4


def estimate_tokens(text: str) -> int:
    return len(text) // _CHARS_PER_TOKEN


@dataclass(frozen=True)
class ConversationTurn:
    """One user message and everything that followed it until the next user
    message -- assistant prose, assistant tool_calls, tool results, and any
    post-approval messages appended by resolve_confirmation().

    The turn is the unit of truncation because it is the smallest span that is
    *self-contained* with respect to OpenAI-compatible tool-calling rules: an
    assistant `tool_calls` message and its matching `tool` results are always
    produced within one turn, so keeping or dropping whole turns can never
    orphan a tool result from its call. Cutting on message boundaries instead
    requires a repair pass afterwards, and gets it wrong the moment a new
    message shape appears.
    """

    messages: tuple[dict, ...]

    @property
    def estimated_tokens(self) -> int:
        return estimate_tokens(json.dumps(list(self.messages), default=str))


def split_into_turns(history: list[dict]) -> list[ConversationTurn]:
    """Groups a flat message list into turns, each beginning with a user message.

    Any messages before the first user message (not produced by the normal flow,
    but possible in older or hand-seeded conversations) become a leading turn of
    their own rather than being silently dropped.
    """
    turns: list[ConversationTurn] = []
    current: list[dict] = []

    for message in history:
        if message.get("role") == "user" and current:
            turns.append(ConversationTurn(messages=tuple(current)))
            current = []
        current.append(message)

    if current:
        turns.append(ConversationTurn(messages=tuple(current)))
    return turns


def select_recent_turns(
    turns: list[ConversationTurn], max_tokens: int
) -> tuple[list[ConversationTurn], list[ConversationTurn]]:
    """Returns `(kept, dropped)` -- the newest turns fitting in `max_tokens`, and
    the older ones that didn't.

    Returning the dropped turns rather than discarding them is the seam future
    conversation summarisation plugs into: a summariser condenses `dropped` into
    a single synthetic message and prepends it to `kept`, with no change to
    turn-splitting, budgeting, or CoreAgent. Nothing summarises today.

    The newest turn is always kept even if it alone exceeds the budget. A turn
    cannot be split without risking the tool-call invariant, so the honest
    choice is one oversized request over dropping the exchange being answered.
    """
    kept: list[ConversationTurn] = []
    total = 0

    for turn in reversed(turns):
        turn_tokens = turn.estimated_tokens
        if kept and total + turn_tokens > max_tokens:
            break
        kept.append(turn)
        total += turn_tokens

    kept.reverse()
    dropped = turns[: len(turns) - len(kept)]
    return kept, dropped


def trim_history(history: list[dict], max_tokens: int) -> list[dict]:
    """Windows `history` down to the most recent complete turns fitting in an
    approximate `max_tokens` budget. `max_tokens <= 0` disables trimming."""
    if max_tokens <= 0:
        return history

    kept, _dropped = select_recent_turns(split_into_turns(history), max_tokens)
    return [message for turn in kept for message in turn.messages]
