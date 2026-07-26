from app.workflows.registry import WorkflowRegistry


def test_discover_finds_no_workflows_when_none_are_defined_yet():
    # No WorkflowDefinition modules exist under app/workflows/ yet -- discovery
    # should complete cleanly rather than error, mirroring ToolRegistry's own
    # tolerance for an empty capability directory.
    registry = WorkflowRegistry().discover()
    assert registry.all() == []
    assert registry.get("anything") is None
