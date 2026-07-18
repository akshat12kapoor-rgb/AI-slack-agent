import importlib
import pkgutil

import app.tools as tools_pkg
from app.tools.base import Tool

_SKIP_SUFFIXES = (".base", ".registry")


class ToolRegistry:
    """Discovers Tool instances under app/tools/* with zero manual registration.

    Adding a new Tool means adding a module under app/tools/ that defines a
    module-level Tool instance — nothing here or in the Core Agent needs to change.
    """

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def discover(self) -> "ToolRegistry":
        for module_info in pkgutil.walk_packages(
            tools_pkg.__path__, prefix=f"{tools_pkg.__name__}."
        ):
            if module_info.name.endswith(_SKIP_SUFFIXES) or ".providers" in module_info.name:
                continue
            module = importlib.import_module(module_info.name)
            for attr in vars(module).values():
                if isinstance(attr, Tool):
                    self._tools[attr.name] = attr
        return self

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def get_tool_schemas(self) -> list[dict]:
        return [tool.to_ollama_schema() for tool in self._tools.values()]

    def categories(self) -> set[str]:
        return {tool.category for tool in self._tools.values()}

    def by_category(self, category: str) -> list[Tool]:
        return [tool for tool in self._tools.values() if tool.category == category]
