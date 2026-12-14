from app.tools.registry import ToolRegistry


def test_discover_finds_calendar_tools() -> None:
    registry = ToolRegistry().discover()

    names = {tool.name for tool in registry.all()}
    assert {"list_events", "create_event", "update_event", "delete_event"} <= names


def test_discover_finds_web_browse_tool() -> None:
    registry = ToolRegistry().discover()

    names = {tool.name for tool in registry.all()}
    assert "fetch_webpage" in names
    tool = registry.get("fetch_webpage")
    assert tool is not None
    assert "url" in tool.input_schema.model_json_schema()["properties"]


def test_discover_finds_web_search_tool() -> None:
    registry = ToolRegistry().discover()

    names = {tool.name for tool in registry.all()}
    assert "search_web" in names
    tool = registry.get("search_web")
    assert tool is not None
    assert "query" in tool.input_schema.model_json_schema()["properties"]


def test_discover_finds_browser_action_tool() -> None:
    registry = ToolRegistry().discover()

    names = {tool.name for tool in registry.all()}
    assert "browser_action" in names
    tool = registry.get("browser_action")
    assert tool is not None
    assert "operation" in tool.input_schema.model_json_schema()["properties"]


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


def test_categories_reflects_discovered_tools() -> None:
    registry = ToolRegistry().discover()

    # every real tool currently defaults to "general" until step 3 (metadata
    # retrofit) gives Calendar/Gmail their own categories -- this just confirms
    # the aggregation itself works against whatever discover() actually found.
    assert registry.categories() == {tool.category for tool in registry.all()}


def test_by_category_returns_only_matching_tools() -> None:
    registry = ToolRegistry().discover()

    for category in registry.categories():
        matched = registry.by_category(category)
        assert matched  # every category present must have at least one tool
        assert all(tool.category == category for tool in matched)
