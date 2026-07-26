import importlib
import pkgutil

import app.workflows as workflows_pkg
from app.workflows.base import WorkflowDefinition

_SKIP_SUFFIXES = (".base", ".registry", ".engine", ".runs")


class WorkflowRegistry:
    """Discovers WorkflowDefinition instances under app/workflows/* with zero
    manual registration -- identical convention to ToolRegistry
    (app/tools/registry.py). Adding a workflow means adding a module that
    defines a module-level WorkflowDefinition instance; nothing here or in
    WorkflowEngine needs to change.
    """

    def __init__(self) -> None:
        self._workflows: dict[str, WorkflowDefinition] = {}

    def discover(self) -> "WorkflowRegistry":
        for module_info in pkgutil.walk_packages(
            workflows_pkg.__path__, prefix=f"{workflows_pkg.__name__}."
        ):
            if module_info.name.endswith(_SKIP_SUFFIXES):
                continue
            module = importlib.import_module(module_info.name)
            for attr in vars(module).values():
                if isinstance(attr, WorkflowDefinition):
                    self._workflows[attr.name] = attr
        return self

    def get(self, name: str) -> WorkflowDefinition | None:
        return self._workflows.get(name)

    def all(self) -> list[WorkflowDefinition]:
        return list(self._workflows.values())
