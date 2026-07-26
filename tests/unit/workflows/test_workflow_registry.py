from app.workflows.registry import WorkflowRegistry


def test_discover_finds_committed_workflows_under_the_library_package():
    # app/workflows/library/file_update_and_commit.py is the first real,
    # committed WorkflowDefinition -- discovery should find it the same way
    # ToolRegistry finds Tools under app/tools/gmail/, app/tools/calendar/.
    registry = WorkflowRegistry().discover()

    assert registry.get("file_update_and_commit") is not None
    assert registry.get("anything") is None


def test_discover_tolerates_no_workflows_when_none_match_a_query():
    registry = WorkflowRegistry().discover()

    assert registry.get("does-not-exist") is None
