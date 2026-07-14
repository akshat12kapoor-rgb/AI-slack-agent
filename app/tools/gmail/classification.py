import json
from collections.abc import Callable
from enum import Enum

from app.llm.base import LLMClient
from app.tools.gmail.schemas import EmailSummary


class HeuristicVerdict(str, Enum):
    MATCH = "match"
    NO_MATCH = "no_match"
    AMBIGUOUS = "ambiguous"


HeuristicFn = Callable[[EmailSummary], HeuristicVerdict]


def classify(
    candidates: list[EmailSummary],
    heuristic: HeuristicFn,
    category_description: str,
    llm: LLMClient | None,
) -> list[EmailSummary]:
    """Shared engine behind every gmail_find_* tool. Cheap deterministic heuristics
    decide the clear cases for free; only whatever's genuinely ambiguous goes into
    one batched LLM call (never one call per email), fed only sender/subject/snippet
    — never full bodies, keeping context usage bounded regardless of inbox size.
    """
    confirmed: list[EmailSummary] = []
    ambiguous: list[EmailSummary] = []

    for email in candidates:
        verdict = heuristic(email)
        if verdict is HeuristicVerdict.MATCH:
            confirmed.append(email)
        elif verdict is HeuristicVerdict.AMBIGUOUS:
            ambiguous.append(email)
        # NO_MATCH candidates are simply dropped.

    if ambiguous and llm is not None:
        confirmed.extend(_classify_ambiguous_with_llm(ambiguous, category_description, llm))

    return confirmed


def _classify_ambiguous_with_llm(
    candidates: list[EmailSummary], category_description: str, llm: LLMClient
) -> list[EmailSummary]:
    items = [
        {"index": i, "sender": e.sender, "subject": e.subject, "snippet": e.snippet}
        for i, e in enumerate(candidates)
    ]
    prompt = (
        "Below are emails, given only as sender/subject/snippet. Decide which ones match "
        f"this category: {category_description}\n\n"
        f"Emails:\n{json.dumps(items)}\n\n"
        'Respond with ONLY a JSON array of the matching "index" values, e.g. [0, 2]. '
        "No other text."
    )
    response = llm.chat([{"role": "user", "content": prompt}])
    try:
        indices = json.loads(response.content or "[]")
    except (json.JSONDecodeError, TypeError):
        return []

    if not isinstance(indices, list):
        return []

    return [candidates[i] for i in indices if isinstance(i, int) and 0 <= i < len(candidates)]
