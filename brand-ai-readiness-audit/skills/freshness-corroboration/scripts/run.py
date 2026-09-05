#!/usr/bin/env python3
"""Entrypoint for freshness-corroboration.

Two checks are wired: modification_signals and entity_identity. The third
signal in the skill description - superseded claims corroborated across the
web - requires querying external assistants and cross-checking against
Google, which the audit process cannot do autonomously. It is recorded as
skipped in coverage rather than silently omitted.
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

from checks.entity_identity import check_entity_identity
from checks.fact_freshness_delta import check_fact_freshness_delta
from checks.modification_signals import check_modification_signals


CHECKS_RUN = ["modification_signals", "entity_identity", "fact_freshness_delta"]
CHECKS_SKIPPED = [(
    "superseded_claims_corroboration",
    "requires querying external assistants and cross-checking against Google - "
    "see research/tier_b_c_queries.md for the manual protocol",
)]


def run_checks(
    crawl_result: CrawlResult,
    sitemap: SitemapResult,
    fetcher: Fetcher,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start
    for check in (
        lambda c: check_modification_signals(crawl_result, sitemap, c),
        lambda c: check_entity_identity(crawl_result, c),
        lambda c: check_fact_freshness_delta(crawl_result, sitemap, c),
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
    for check_name, reason in CHECKS_SKIPPED:
        coverage.skip(check_name, reason)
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
