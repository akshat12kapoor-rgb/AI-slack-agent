from typing import Literal

from pydantic import BaseModel, Field

from app.tools.web.base import WebTool


class BrowserActionArgs(BaseModel):
    operation: Literal["goto", "click", "fill", "press", "read"]
    url: str | None = None
    selector: str | None = None
    text: str | None = None
    key: str | None = None
    timeout_ms: int = Field(default=30000, ge=5000, le=120000)


class BrowserActionResult(BaseModel):
    operation: str
    url: str | None = None
    title: str | None = None
    content: str | None = None
    selector: str | None = None
    success: bool = True
    message: str | None = None


class BrowserActionTool(WebTool):
    name = "browser_action"
    description = (
        "Use a real browser to open a public page, click elements, fill forms, press keys, "
        "and read the rendered page text. This is a general-purpose web automation tool for "
        "public pages only; do not use it for private or sensitive destinations."
    )
    input_schema = BrowserActionArgs
    requires_approval = False
    verbs = frozenset({"browse", "open", "click", "fill", "type", "read", "navigate"})
    entities = frozenset({"browser", "page", "site", "element", "form", "website"})

    def execute(self, args: BrowserActionArgs) -> BaseModel:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:  # pragma: no cover - exercised only in real environment
            raise RuntimeError(
                "Playwright is not installed. Run `python -m pip install playwright` and "
                "`python -m playwright install chromium` before using the browser tool."
            ) from exc

        if args.operation in {"goto", "click", "fill", "press", "read"} and args.url is None:
            raise ValueError("A URL is required for browser operations.")

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            try:
                if args.url:
                    page.goto(args.url, wait_until="domcontentloaded", timeout=args.timeout_ms)

                if args.operation == "click":
                    if not args.selector:
                        raise ValueError("A selector is required for click operations.")
                    page.click(args.selector, timeout=args.timeout_ms)
                    content = page.locator("body").inner_text(timeout=args.timeout_ms)
                elif args.operation == "fill":
                    if not args.selector or not args.text:
                        raise ValueError("Both selector and text are required for fill operations.")
                    page.fill(args.selector, args.text, timeout=args.timeout_ms)
                    content = page.locator("body").inner_text(timeout=args.timeout_ms)
                elif args.operation == "press":
                    if not args.selector or not args.key:
                        raise ValueError("Both selector and key are required for press operations.")
                    page.locator(args.selector).press(args.key, timeout=args.timeout_ms)
                    content = page.locator("body").inner_text(timeout=args.timeout_ms)
                elif args.operation == "read":
                    if args.selector:
                        content = page.locator(args.selector).inner_text(timeout=args.timeout_ms)
                    else:
                        content = page.locator("body").inner_text(timeout=args.timeout_ms)
                else:
                    content = page.locator("body").inner_text(timeout=args.timeout_ms)

                return BrowserActionResult(
                    operation=args.operation,
                    url=args.url,
                    title=page.title(),
                    content=(content[:12000] + "...") if content and len(content) > 12000 else content,
                    selector=args.selector,
                    success=True,
                    message=f"{args.operation} completed successfully.",
                )
            finally:
                browser.close()


browser_action_tool = BrowserActionTool()
