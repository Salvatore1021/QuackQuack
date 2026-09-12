#!/usr/bin/env python3
"""Entrypoint for crawl-render-audit. URL in, a schema-valid Report JSON on stdout.

All five checks are wired: crawlability, render_gap, structured_data,
fact_explicitness, sitemap_health. When invoked directly this script does
its own crawl; the orchestrator instead calls ``run_checks()`` on a shared
``CrawlResult`` so all four skills reuse one crawl within the budget.

Dual-layout import bootstrap: in the dev tree, common/ lives at the
marketplace root, three directories up from this file
(skills/crawl-render-audit/scripts/ -> skills/crawl-render-audit/ -> skills/ ->
marketplace root). After packaging, tools/package_marketplace.py vendors a copy
into this skill's own scripts/common/, alongside this file. The same run.py
must work unmodified in both layouts, so it tries the vendored location first
and falls back to the dev-tree root.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))  # so `checks` resolves as a package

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

from checks.crawlability import check_crawlability
from checks.fact_explicitness import check_fact_explicitness
from checks.js_dependent_content import check_js_dependent_content
from checks.orphaned_pages import check_orphaned_pages
from checks.render_gap import check_render_gap
from checks.sitemap_health import check_sitemap_health
from checks.structured_data import check_structured_data


CHECKS_RUN = [
    "crawlability",
    "render_gap",
    "structured_data",
    "fact_explicitness",
    "orphaned_pages",
    "sitemap_health",
    "js_dependent_content",
]


def run_checks(
    crawl_result: CrawlResult,
    sitemap: SitemapResult,
    fetcher: Fetcher,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    """Run every check in this skill against an already-crawled result.

    Split from ``audit()`` so the orchestrator can share one crawl across the
    three detector skills. The counter threads through each check so ids are
    globally unique in the merged report.
    """
    findings: list[Finding] = []
    outcomes: list = []
    counter = counter_start

    for check in (
        lambda c: check_crawlability(crawl_result, fetcher, c),
        lambda c: check_render_gap(crawl_result, c),
        lambda c: check_structured_data(crawl_result, c),
        lambda c: check_fact_explicitness(crawl_result, c),
        lambda c: check_orphaned_pages(crawl_result, c),
        lambda c: check_sitemap_health(sitemap, crawl_result, fetcher, c),
        lambda c: check_js_dependent_content(crawl_result, c),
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
    """Standalone entrypoint: crawl a site and run every check in this skill."""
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
