from pydantic import BaseModel

from app.tools.base import Tool


def execute_tool(tool: Tool, arguments: dict) -> BaseModel:
    """Validates arguments against the tool's schema and executes it. Exceptions
    propagate to the caller -- CoreAgent and WorkflowEngine each want a different
    error-handling policy on top of this (a conversational fallback message fed
    back to the LLM vs. retry-then-branch), so this only does the shared part.
    """
    args = tool.input_schema(**arguments)
    return tool.execute(args)
