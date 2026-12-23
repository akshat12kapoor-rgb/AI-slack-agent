import html
import os
import re
from html.parser import HTMLParser
from urllib.parse import quote_plus

import httpx
from pydantic import BaseModel, Field

from app.tools.web.base import WebTool


class SearchWebArgs(BaseModel):
    query: str = Field(..., min_length=1)
    max_results: int = Field(default=5, ge=1, le=10)


class SearchResultItem(BaseModel):
    title: str
    url: str
    snippet: str


class SearchWebResult(BaseModel):
    query: str
    results: list[SearchResultItem]


class _DuckDuckGoResultParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._results: list[dict[str, str]] = []
        self._current_link: str | None = None
        self._title_parts: list[str] = []
        self._snippet_parts: list[str] = []
        self._capturing_title = False
        self._capturing_snippet = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_map = {key: value or "" for key, value in attrs}
        classes = attrs_map.get("class", "").split()
        if tag == "a" and "result-link" in classes:
            href = attrs_map.get("href", "")
            if href.startswith("http"):
                self._current_link = href
                self._title_parts = []
                self._snippet_parts = []
                self._capturing_title = True
        if tag == "span" and "result__snippet" in classes and self._current_link is not None:
            self._capturing_snippet = True
            self._snippet_parts = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._current_link is not None and self._capturing_title:
            title = " ".join(part.strip() for part in self._title_parts if part.strip())
            snippet = " ".join(part.strip() for part in self._snippet_parts if part.strip())
            if title or snippet:
                self._results.append({
                    "title": html.unescape(title) or "Untitled",
                    "url": self._current_link,
                    "snippet": html.unescape(snippet),
                })
            self._current_link = None
            self._title_parts = []
            self._snippet_parts = []
            self._capturing_title = False
            self._capturing_snippet = False
        if tag == "span" and self._capturing_snippet:
            self._capturing_snippet = False

    def handle_data(self, data: str) -> None:
        if self._capturing_title and self._current_link is not None:
            self._title_parts.append(data)
        elif self._capturing_snippet and self._current_link is not None:
            self._snippet_parts.append(data)

    @property
    def results(self) -> list[dict[str, str]]:
        return self._results


def _duckduckgo_results(query: str, max_results: int) -> list[SearchResultItem]:
    params = {"q": query}
    response = httpx.get(
        "https://html.duckduckgo.com/html/",
        params=params,
        headers={"User-Agent": "JARVIS/1.0 (search-web tool)"},
        timeout=30.0,
    )
    response.raise_for_status()

    parser = _DuckDuckGoResultParser()
    parser.feed(response.text)
    parser.close()
    items = parser.results[:max_results]
    return [SearchResultItem(title=item["title"], url=item["url"], snippet=item.get("snippet", "")) for item in items]


def _brave_results(query: str, max_results: int) -> list[SearchResultItem]:
    api_key = os.getenv("BRAVE_API_KEY")
    if not api_key:
        return []

    response = httpx.get(
        "https://api.search.brave.com/res/v1/web/search",
        params={"q": query, "count": max_results},
        headers={"Accept": "application/json", "X-Subscription-Token": api_key},
        timeout=30.0,
    )
    response.raise_for_status()
    payload = response.json()

    results = []
    for item in payload.get("web", {}).get("results", [])[:max_results]:
        results.append(
            SearchResultItem(
                title=item.get("title") or "Untitled",
                url=item.get("url") or "",
                snippet=item.get("description") or "",
            )
        )
    return results


class SearchWebTool(WebTool):
    name = "search_web"
    description = (
        "Search the public web for current information. Use this when the user asks for a fact, "
        "news update, company information, or a recent page that may not already exist in the workspace."
    )
    input_schema = SearchWebArgs
    requires_approval = False
    verbs = frozenset({"search", "find", "lookup", "look up", "query"})
    entities = frozenset({"web", "search", "website", "result", "fact"})

    def execute(self, args: SearchWebArgs) -> BaseModel:
        if os.getenv("BRAVE_API_KEY"):
            results = _brave_results(args.query, args.max_results)
        else:
            results = _duckduckgo_results(args.query, args.max_results)

        if not results:
            return SearchWebResult(query=args.query, results=[])
        return SearchWebResult(query=args.query, results=results)


search_web_tool = SearchWebTool()
