import re
from html.parser import HTMLParser

import httpx
from pydantic import BaseModel, Field

from app.tools.web.base import WebTool


class _HTMLTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []

    def handle_data(self, data: str) -> None:
        text = " ".join(data.split())
        if text:
            self._parts.append(text)

    def get_text(self) -> str:
        return " ".join(self._parts)


class FetchWebpageArgs(BaseModel):
    url: str
    max_chars: int = Field(default=12000, ge=200, le=50000)


class FetchWebpageResult(BaseModel):
    url: str
    title: str | None = None
    content: str


def _strip_html(raw_html: str) -> str:
    parser = _HTMLTextExtractor()
    parser.feed(raw_html)
    parser.close()
    return parser.get_text()


class FetchWebpageTool(WebTool):
    name = "fetch_webpage"
    description = (
        "Fetch a public webpage and return the readable text content so the agent can answer "
        "questions based on the page content. Use this only for public web pages; do not browse "
        "sensitive or private sites."
    )
    input_schema = FetchWebpageArgs
    requires_approval = False
    verbs = frozenset({"fetch", "browse", "read", "open", "view"})

    def execute(self, args: FetchWebpageArgs) -> BaseModel:
        response = httpx.get(
            args.url,
            timeout=30.0,
            follow_redirects=True,
            headers={"User-Agent": "JARVIS/1.0 (web-browse tool)"},
        )
        response.raise_for_status()

        title_match = re.search(r"<title[^>]*>(.*?)</title>", response.text, flags=re.IGNORECASE | re.DOTALL)
        title = re.sub(r"\s+", " ", title_match.group(1)).strip() if title_match else None
        content = _strip_html(response.text)
        if len(content) > args.max_chars:
            content = content[: args.max_chars].rstrip() + "..."

        return FetchWebpageResult(url=args.url, title=title, content=content)


fetch_webpage_tool = FetchWebpageTool()
