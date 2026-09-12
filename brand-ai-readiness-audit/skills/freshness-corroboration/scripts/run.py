#!/usr/bin/env python3
"""Entrypoint for freshness-corroboration.

Three checks always run: modification_signals, entity_identity, and
fact_freshness_delta. A fourth, external_corroboration, is dependency-injected
and off by default: this script has no live search capability of its own and
ships with no SERP vendor dependency, so it only has real effect when a caller
passes ``search_fn`` to ``run_checks()``/``audit()`` (see
``checks/external_corroboration.py`` and ``references/external-corroboration.md``).
Standalone CLI use (``python scripts/run.py <url>``) never supplies one, so the
default audit stays fully deterministic; the skip is recorded honestly in
coverage rather than the check being silently omitted.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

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
from checks.external_corroboration import (SearchFn, check_external_corroboration,
                                          check_sameas_profiles)
from checks.fact_freshness_delta import check_fact_freshness_delta
from checks.modification_signals import check_modification_signals


CHECKS_RUN = ["modification_signals", "entity_identity", "fact_freshness_delta",
              "sameas_profiles"]
CHECKS_SKIPPED = [(
    "external_corroboration",
    "no search_fn was supplied - this bash-invoked script has no live search "
    "capability of its own and the marketplace ships with no SERP vendor "
    "dependency; see references/external-corroboration.md for the interface "
    "an integrator can wire in, and research/tier_b_c_queries.md for the "
    "manual protocol",
)]


def run_checks(
    crawl_result: CrawlResult,
    sitemap: SitemapResult,
    fetcher: Fetcher,
    counter_start: int = 1,
    search_fn: Optional[SearchFn] = None,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    outcomes: list = []
    counter = counter_start
    for check in (
        lambda c: check_modification_signals(crawl_result, sitemap, c),
        lambda c: check_entity_identity(crawl_result, c),
        lambda c: check_fact_freshness_delta(crawl_result, sitemap, c),
        lambda c: check_sameas_profiles(crawl_result, fetcher, c),
        lambda c: check_external_corroboration(crawl_result, search_fn, c),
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


def audit(
    url: str,
    *,
    max_pages: int = 15,
    total_seconds: float = 120.0,
    search_fn: Optional[SearchFn] = None,
) -> Report:
    budget = Budget(max_pages=max_pages, total_seconds=total_seconds, per_origin_delay=0.4)
    fetcher = Fetcher(budget)
    crawler = Crawler(fetcher, budget)

    sitemap = fetch_sitemaps(fetcher, url, budget=budget)
    crawl_result = crawler.crawl(url, sitemap_urls=sitemap.urls, per_template=5)

    findings, _ = run_checks(crawl_result, sitemap, fetcher, search_fn=search_fn)

    checks_run = list(CHECKS_RUN)
    checks_skipped = list(CHECKS_SKIPPED)
    if search_fn is not None:
        checks_run.append("external_corroboration")
        checks_skipped = []

    coverage = Coverage(
        checks_run=checks_run,
        pages_fetched=budget.pages_fetched,
        robots_disallowed_paths=budget.robots_disallowed,
        elapsed_seconds=budget.elapsed,
    )
    for check_name, reason in checks_skipped:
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
