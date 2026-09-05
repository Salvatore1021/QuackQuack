"""Optional JavaScript render pass. Requires Playwright at runtime.

The default audit path fetches with ``requests`` and sees exactly what a
non-executing crawler sees. That is the honest baseline: it tells the operator
what happens to their site in front of the crawlers that do not run JS
(OpenAI's default fetcher, Bing's initial pass, most RSS/aggregator crawlers,
every custom scraper without a headless-browser dependency).

But some assistants and search engines *do* run JS (Googlebot's rendering
service, Perplexity, Google's SGE stack). To reason about what they see, the
same site has to be re-fetched with a headless browser and compared against
the raw HTML. This module does the re-fetch; the ``js_dependent_content``
detector does the comparison.

Kept optional because Playwright is a ~50 MB download at first install and
ships with its own browser binaries. A default install of this marketplace
requires only ``requests`` + ``beautifulsoup4``. Passing ``--render`` opts in.
"""
from __future__ import annotations

from typing import Iterable, Optional

from .parse_html import ParsedPage, parse

__all__ = ["PLAYWRIGHT_INSTALL_HINT", "PlaywrightMissing", "render_pages"]


PLAYWRIGHT_INSTALL_HINT = (
    "Playwright is not installed. To use --render:\n"
    "    pip install playwright\n"
    "    python -m playwright install chromium"
)


class PlaywrightMissing(RuntimeError):
    """Raised when --render is requested but Playwright is not importable."""


def _import_playwright():
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError as exc:
        raise PlaywrightMissing(PLAYWRIGHT_INSTALL_HINT) from exc
    return sync_playwright


def render_pages(
    urls: Iterable[str],
    *,
    timeout_ms: int = 15000,
    user_agent: Optional[str] = None,
    deadline_epoch: Optional[float] = None,
) -> dict[str, ParsedPage]:
    """Render each URL with a headless browser and return re-parsed ParsedPage objects.

    Uses one browser context for the whole batch so cookie/cache state persists
    between pages the way it does in a real session. Yields early if
    ``deadline_epoch`` is reached - callers should pass the same wall-clock
    deadline they gave to the network Fetcher so rendering stays inside the
    whole-audit budget.
    """
    import time
    sync_playwright = _import_playwright()

    out: dict[str, ParsedPage] = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            context_kwargs: dict = {}
            if user_agent:
                context_kwargs["user_agent"] = user_agent
            context = browser.new_context(**context_kwargs)
            for url in urls:
                if deadline_epoch is not None and time.time() >= deadline_epoch:
                    break
                page = context.new_page()
                try:
                    # networkidle waits for network to be quiet, which is the
                    # right proxy for "the SPA has finished hydrating". Fall
                    # back to domcontentloaded on timeout - a partial render
                    # is still more than the raw fetch shows.
                    try:
                        page.goto(url, wait_until="networkidle", timeout=timeout_ms)
                    except Exception:
                        try:
                            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                        except Exception:
                            page.close()
                            continue
                    html = page.content()
                    final_url = page.url or url
                    out[url] = parse(html, final_url, status=200)
                finally:
                    page.close()
            context.close()
        finally:
            browser.close()
    return out
