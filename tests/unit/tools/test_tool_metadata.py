from unittest.mock import patch

import pytest
from pydantic import BaseModel

from app.tools.base import Tool, ToolMetadata


class _Args(BaseModel):
    x: int = 0


def _make_tool_class(**metadata_attrs):
    """Builds a fresh, uniquely-named concrete Tool subclass per call, so
    __init_subclass__ fires once per test with exactly the attrs under test."""
    attrs = {
        "name": "test_tool",
        "description": "a test tool",
        "input_schema": _Args,
        "execute": lambda self, args: args,
        **metadata_attrs,
    }
    return type("DynamicTestTool", (Tool,), attrs)


def test_default_metadata_is_general_with_no_signal():
    with patch("app.tools.base.logger"):
        cls = _make_tool_class()

    instance = cls()
    meta = instance.metadata()

    assert meta == ToolMetadata(category="general", keywords=frozenset(), verbs=frozenset(), entities=frozenset(), priority=1.0)


def test_capability_base_metadata_is_inherited_without_repeating():
    with patch("app.tools.base.logger"):

        class CapabilityBase(Tool):
            category = "widgets"
            keywords = frozenset({"widget", "gadget"})

        class LeafTool(CapabilityBase):
            name = "widget_create"
            description = "creates a widget"
            input_schema = _Args
            verbs = frozenset({"create"})

            def execute(self, args):
                return args

    meta = LeafTool().metadata()

    assert meta.category == "widgets"
    assert meta.keywords == {"widget", "gadget"}
    assert meta.verbs == {"create"}


def test_subclass_can_extend_inherited_keywords_with_union():
    with patch("app.tools.base.logger"):

        class CapabilityBase(Tool):
            category = "widgets"
            keywords = frozenset({"widget"})

        class LeafTool(CapabilityBase):
            name = "widget_special"
            description = "a special widget tool"
            input_schema = _Args
            keywords = CapabilityBase.keywords | {"special"}

            def execute(self, args):
                return args

    assert LeafTool().metadata().keywords == {"widget", "special"}


def test_keywords_are_immutable_frozensets():
    with patch("app.tools.base.logger"):
        cls = _make_tool_class(keywords=frozenset({"a"}))

    with pytest.raises(AttributeError):
        cls.keywords.add("b")  # type: ignore[attr-defined]


def test_init_subclass_warns_when_metadata_is_entirely_default():
    with patch("app.tools.base.logger") as mock_logger:
        _make_tool_class()

    mock_logger.warning.assert_called_once()
    assert mock_logger.warning.call_args[0][0] == "tool_missing_routing_metadata"


def test_init_subclass_does_not_warn_when_metadata_is_set():
    with patch("app.tools.base.logger") as mock_logger:
        _make_tool_class(category="widgets", keywords=frozenset({"widget"}))

    mock_logger.warning.assert_not_called()
