#!/usr/bin/env python3
"""Entrypoint for engagement-audit.

Four checks are wired: orientation, navigation_depth, dead_ends, next_steps.
All four operate on the crawl result alone - no additional network is needed
beyond what the shared crawl already fetched.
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

from checks.dead_ends import check_dead_ends
from checks.navigation_depth import check_navigation_depth
from checks.next_steps import check_next_steps
from checks.orientation import check_orientation


CHECKS_RUN = ["orientation", "navigation_depth", "dead_ends", "next_steps"]


def run_checks(
    crawl_result: CrawlResult,
    sitemap: SitemapResult,       # unused, kept for symmetry with other skills
    fetcher: Fetcher,             # unused
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start
    for check in (
        lambda c: check_orientation(crawl_result, c),
        lambda c: check_navigation_depth(crawl_result, c),
        lambda c: check_dead_ends(crawl_result, c),
        lambda c: check_next_steps(crawl_result, c),
    ):
        new_findings, counter = check(counter)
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
