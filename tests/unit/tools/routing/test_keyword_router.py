from unittest.mock import patch

from pydantic import BaseModel

from app.tools.base import Tool
from app.tools.routing.base import RoutingQuery
from app.tools.routing.keyword_router import KeywordToolRouter


class _Args(BaseModel):
    pass


def _tool(name: str, **metadata_attrs) -> Tool:
    """Builds a throwaway concrete Tool instance with the given metadata, without
    tripping the zero-signal warning noise for tools that intentionally have none
    (some tests want to verify that exact case)."""
    with patch("app.tools.base.logger"):
        cls = type(
            f"Fake_{name}",
            (Tool,),
            {
                "name": name,
                "description": name,
                "input_schema": _Args,
                "execute": lambda self, args: args,
                **metadata_attrs,
            },
        )
    return cls()


def test_verb_match_ranks_above_keyword_only_match():
    router = KeywordToolRouter()
    verb_tool = _tool("archive_tool", category="gmail", verbs=frozenset({"archive"}))
    keyword_only_tool = _tool("gmail_generic", category="gmail", keywords=frozenset({"email"}))

    ranked = router.rank(RoutingQuery(text="archive this email"), [keyword_only_tool, verb_tool])

    assert [r.tool.name for r in ranked] == ["archive_tool", "gmail_generic"]


def test_tool_with_no_matching_terms_scores_zero():
    router = KeywordToolRouter()
    unrelated = _tool("calendar_tool", category="calendar", keywords=frozenset({"calendar", "event"}))

    ranked = router.rank(RoutingQuery(text="archive this email"), [unrelated])

    assert ranked[0].score == 0.0


def test_matching_is_case_insensitive():
    router = KeywordToolRouter()
    tool = _tool("archive_tool", category="gmail", verbs=frozenset({"archive"}))

    ranked = router.rank(RoutingQuery(text="ARCHIVE this Email"), [tool])

    assert ranked[0].score > 0.0


def test_priority_scales_the_score():
    router = KeywordToolRouter()
    normal = _tool("normal_tool", category="gmail", verbs=frozenset({"archive"}), priority=1.0)
    boosted = _tool("boosted_tool", category="gmail", verbs=frozenset({"archive"}), priority=2.0)

    ranked = router.rank(RoutingQuery(text="archive this"), [normal, boosted])

    assert ranked[0].tool.name == "boosted_tool"
    assert ranked[0].score == ranked[1].score * 2


def test_empty_query_scores_everything_zero_without_crashing():
    router = KeywordToolRouter()
    tool = _tool("archive_tool", category="gmail", verbs=frozenset({"archive"}))

    ranked = router.rank(RoutingQuery(text=""), [tool])

    assert ranked[0].score == 0.0


def test_combined_verb_keyword_entity_match_outranks_partial_match():
    router = KeywordToolRouter()
    full_match = _tool(
        "unsubscribe_tool",
        category="gmail",
        verbs=frozenset({"unsubscribe"}),
        keywords=frozenset({"email"}),
        entities=frozenset({"newsletter"}),
    )
    partial_match = _tool("gmail_generic", category="gmail", keywords=frozenset({"email"}))

    ranked = router.rank(
        RoutingQuery(text="unsubscribe me from this newsletter email"), [partial_match, full_match]
    )

    assert ranked[0].tool.name == "unsubscribe_tool"
    assert ranked[0].score > ranked[1].score


def test_rank_returns_every_tool_given_not_just_matches():
    router = KeywordToolRouter()
    matching = _tool("archive_tool", category="gmail", verbs=frozenset({"archive"}))
    non_matching = _tool("calendar_tool", category="calendar", keywords=frozenset({"calendar"}))

    ranked = router.rank(RoutingQuery(text="archive this email"), [matching, non_matching])

    assert len(ranked) == 2
