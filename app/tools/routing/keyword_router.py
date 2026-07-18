import re

from app.tools.base import Tool
from app.tools.routing.base import RankedTool, RoutingQuery, ToolRouter

_WORD_RE = re.compile(r"[a-z0-9']+")

# Verbs are the strongest intent signal ("archive" implies a mutation is wanted),
# keywords the second-strongest (the domain the message is about), entities the
# weakest (specific nouns within a domain, e.g. "newsletter"). See
# ARCHITECTURE.md for the naming convention these are expected to follow.
VERB_WEIGHT = 0.5
KEYWORD_WEIGHT = 0.3
ENTITY_WEIGHT = 0.2


class KeywordToolRouter(ToolRouter):
    """Deterministic keyword-overlap scoring against each tool's declared
    verbs/keywords/entities. No I/O, no LLM calls. Known ceiling: paraphrases
    without literal keyword overlap ("what's happening with my inbox" without the
    word "email") won't score well -- that's exactly what a future
    SemanticToolRouter, behind this same ToolRouter interface, is for.
    """

    def rank(self, query: RoutingQuery, tools: list[Tool]) -> list[RankedTool]:
        words = set(_WORD_RE.findall(query.text.lower()))

        ranked = [RankedTool(tool=tool, score=self._score(words, tool)) for tool in tools]
        ranked.sort(key=lambda ranked_tool: ranked_tool.score, reverse=True)
        return ranked

    def _score(self, words: set[str], tool: Tool) -> float:
        if not words:
            return 0.0

        meta = tool.metadata()
        verb_hits = len(words & meta.verbs)
        keyword_hits = len(words & meta.keywords)
        entity_hits = len(words & meta.entities)

        # Normalized by the query's own word count (not the tool's metadata size)
        # so a tool with a small, precise vocabulary isn't unfairly rewarded over
        # one with a larger vocabulary just for having fewer terms to match against.
        raw = VERB_WEIGHT * verb_hits + KEYWORD_WEIGHT * keyword_hits + ENTITY_WEIGHT * entity_hits
        return (raw / len(words)) * meta.priority
