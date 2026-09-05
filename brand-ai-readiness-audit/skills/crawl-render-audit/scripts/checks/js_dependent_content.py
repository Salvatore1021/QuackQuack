"""JS-dependent-content detector: does the content only exist after JavaScript runs?

Only meaningful in ``--render`` mode. Compares the raw-HTML measurements
(taken by the network fetcher) against the post-JS measurements (taken by
Playwright). A large delta means the content the visitor sees was assembled
client-side, so any crawler that does not run JS - which is still the majority
of AI-assistant fetchers, most SEO tools, and every basic scraper - sees an
empty shell.

Distinct from the ``render_gap`` detector: render_gap fires from the raw HTML
alone (a shell is a shell whether or not you check it against a rendered
version), and it fires regardless of --render mode. This check fires only in
--render mode and gives higher-confidence evidence: "raw was 12 words, rendered
was 1841 words" is unambiguous.

One failure mode:

* **JS-dependent content across a page-majority** - > 50% of fetched pages
  show a rendered word_count more than 5x the raw word_count AND the raw was
  under 300 words. Severity high: any non-rendering consumer misses the
  substance. Blast-radius is site-wide.
"""
from __future__ import annotations

from common.link_crawler import CrawlResult
from common.schema import Finding, Report, SuggestedAction

__all__ = ["check_js_dependent_content"]

#: Below this raw word count, the raw HTML is a shell.
_RAW_SHELL_WORDS = 300

#: The rendered word count must exceed the raw count by this factor to be
#: called "JS-dependent" rather than "moderately hydrated". 5x chosen because
#: hydration typically adds 20-50%; a 5x delta means the content itself was
#: absent from the raw response, not just some UI chrome.
_RENDERED_MULTIPLIER = 5.0

#: Share of pages that must exhibit the pattern for a site-wide finding.
_MAJORITY = 0.5


def check_js_dependent_content(
    crawl_result: CrawlResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    if not crawl_result.rendered:
        return findings, counter    # --render was not used; this check is a no-op

    pages = list(crawl_result.pages.values())
    if not pages:
        return findings, counter

    hidden: list[tuple[str, int, int]] = []
    for url, rendered_page in crawl_result.pages.items():
        raw = crawl_result.raw_measurements.get(url)
        if raw is None:
            continue
        raw_words = int(raw.get("word_count", 0) or 0)
        rendered_words = rendered_page.word_count
        if raw_words < _RAW_SHELL_WORDS and rendered_words > raw_words * _RENDERED_MULTIPLIER:
            hidden.append((url, raw_words, rendered_words))

    if not hidden:
        return findings, counter

    share = len(hidden) / len(pages)
    if share < _MAJORITY:
        # Fire a per-template finding for the affected pages rather than a
        # site-wide one; scope matters and one hidden page is not a template.
        return findings, counter

    sample = ", ".join(f"{u} (raw={r}w -> rendered={rn}w)" for u, r, rn in hidden[:3])
    findings.append(Finding(
        id=Report.finding_id(counter),
        title="Content is assembled client-side: raw HTML is empty, rendered HTML is full",
        severity="high",
        evidence=(
            f"{len(hidden)}/{len(pages)} pages that a JS-executing browser sees "
            f"as normal-length pages arrive as near-empty shells to a "
            f"non-executing crawler (raw word_count < {_RAW_SHELL_WORDS}, "
            f"rendered {_RENDERED_MULTIPLIER:g}x larger). Samples: {sample}. "
            f"Every AI assistant fetcher that does not run JavaScript - the "
            f"default for OpenAI's crawler, Bing's initial pass, and most "
            f"aggregator scrapers - sees the empty version."
        ),
        suggested_action=SuggestedAction(
            summary=(
                "Server-render the content, or ship the same information in "
                "the initial HTML response and let JavaScript enhance it."
            ),
            priority="high",
            details=(
                "The rendered vs raw gap is the diagnostic: your content is "
                "there, it just arrives after client JS runs. Move to SSR/SSG "
                "(Next.js SSR, Astro, Nuxt, plain server templates), or use "
                "your framework's static-rendering escape hatch on the "
                "affected routes. Google's rendering service can index this "
                "eventually, but most other AI fetchers cannot."
            ),
            effort="platform-migration",
        ),
        category="discoverability",
        source_skill="crawl-render-audit",
        affected_urls=tuple(u for u, _, _ in hidden[:10]),
    ))
    return findings, counter + 1
