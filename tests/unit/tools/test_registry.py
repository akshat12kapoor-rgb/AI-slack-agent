from app.tools.registry import ToolRegistry


def test_discover_finds_calendar_tools() -> None:
    registry = ToolRegistry().discover()

    names = {tool.name for tool in registry.all()}
    assert {"list_events", "create_event", "update_event", "delete_event"} <= names


def test_approval_flags_match_mutating_operations() -> None:
    registry = ToolRegistry().discover()

    assert registry.get("list_events").requires_approval is False
    assert registry.get("create_event").requires_approval is True
    assert registry.get("update_event").requires_approval is True
    assert registry.get("delete_event").requires_approval is True


def test_get_tool_schemas_produces_ollama_function_shape() -> None:
    registry = ToolRegistry().discover()

    schemas = registry.get_tool_schemas()
    list_events_schema = next(s for s in schemas if s["function"]["name"] == "list_events")

    assert list_events_schema["type"] == "function"
    assert "parameters" in list_events_schema["function"]
    assert "start" in list_events_schema["function"]["parameters"]["properties"]
