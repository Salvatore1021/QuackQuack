#!/usr/bin/env python3
"""Entrypoint for engagement-audit.

Eleven checks are wired: orientation, navigation_depth, dead_ends,
next_steps, interstitial_gate, no_site_search, search_state_persistence,
chat_widget_persistence, visible_wayfinding, content_end_orphaning. All
operate on the crawl result alone - no additional network is needed beyond
what the shared crawl already fetched.

``visible_wayfinding`` and ``content_end_orphaning`` additionally accept an
optional ``render_gapped_templates`` mapping (see ``common/render_gap.py``)
so a raw-HTML pass over a template crawl-render-audit already flagged as a
JS shell defers to that finding instead of raising a duplicate one for the
same root cause. Standalone use of this script has no access to
crawl-render-audit's findings, so it always passes an empty mapping -
documented in both skills' ``references/cross-skill-render-gap.md``.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

_DEV_ROOT = _HERE.parent.parent.parent
for _candidate in (_HERE, _DEV_ROOT):
    if (_candidate / "common").is_dir():
        sys.path.insert(0, str(_candidate))
        break
else:
    raise RuntimeError(
        f"cannot locate common/ next to {_HERE} (vendored layout) "
        f"or at {_DEV_ROOT} (dev-tree layout)"
    )

from common.budget import Budget
from common.fetch import Fetcher
from common.link_crawler import CrawlResult, Crawler
from common.schema import Coverage, Finding, Report
from common.sitemap import SitemapResult, fetch_sitemaps

from checks.chat_widget_persistence import check_chat_widget_persistence
from checks.content_end_orphaning import check_content_end_orphaning
from checks.dead_ends import check_dead_ends
from checks.interstitial_gate import check_interstitial_gate
from checks.navigation_depth import check_navigation_depth
from checks.next_steps import check_next_steps
from checks.orientation import check_orientation
from checks.site_search import check_no_site_search, check_search_state_persistence
from checks.visible_wayfinding import check_visible_wayfinding


CHECKS_RUN = [
    "orientation",
    "navigation_depth",
    "dead_ends",
    "next_steps",
    "interstitial_gate",
    "no_site_search",
    "search_state_persistence",
    "chat_widget_persistence",
    "visible_wayfinding",
    "content_end_orphaning",
]


def run_checks(
    crawl_result: CrawlResult,
    sitemap: SitemapResult,
    fetcher: Fetcher,             # unused
    counter_start: int = 1,
    render_gapped_templates: dict = None,
) -> tuple[list[Finding], int]:
    render_gapped_templates = render_gapped_templates or {}
    findings: list[Finding] = []
    outcomes: list = []
    counter = counter_start
    for check in (
        lambda c: check_orientation(crawl_result, c),
        lambda c: check_navigation_depth(crawl_result, c),
        lambda c: check_dead_ends(crawl_result, c),
        lambda c: check_next_steps(crawl_result, c),
        lambda c: check_interstitial_gate(crawl_result, c),
        lambda c: check_no_site_search(crawl_result, sitemap, c),
        lambda c: check_search_state_persistence(crawl_result, c),
        lambda c: check_chat_widget_persistence(crawl_result, c),
        lambda c: check_visible_wayfinding(crawl_result, c, render_gapped_templates),
        lambda c: check_content_end_orphaning(crawl_result, c, render_gapped_templates),
    ):
        # Checks that also report a CheckOutcome return a 3-tuple; the rest
        # still return (findings, counter). Accept both so adding outcome
        # reporting to a check never breaks the dispatcher.
        result = check(counter)
        new_findings, counter = result[0], result[1]
        if len(result) > 2:
            outcomes.extend(result[2])
        findings.extend(new_findings)
    return findings, counter


def audit(url: str, *, max_pages: int = 15, total_seconds: float = 120.0) -> Report:
    budget = Budget(max_pages=max_pages, total_seconds=total_seconds, per_origin_delay=0.4)
    fetcher = Fetcher(budget)
    crawler = Crawler(fetcher, budget)

    sitemap = fetch_sitemaps(fetcher, url, budget=budget)
    crawl_result = crawler.crawl(url, sitemap_urls=sitemap.urls, per_template=5)

    findings, _ = run_checks(crawl_result, sitemap, fetcher)

    coverage = Coverage(
        checks_run=CHECKS_RUN,
        pages_fetched=budget.pages_fetched,
        robots_disallowed_paths=budget.robots_disallowed,
        elapsed_seconds=budget.elapsed,
    )
    if crawl_result.stopped_early:
        coverage.skip("full_crawl", crawl_result.stopped_early)

    return Report(
        site=url,
        audited_at=Report.utc_now(),
        findings=findings,
        coverage=coverage,
    )


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: run.py <url>", file=sys.stderr)
        return 2
    report = audit(sys.argv[1])
    print(report.to_json())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
