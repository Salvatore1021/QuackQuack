"""Unit tests for the opt-in, dependency-injected external_corroboration check.

Run with: pytest tests/test_external_corroboration.py
(from the marketplace root, with requirements-dev.txt installed)
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = _ROOT / "skills" / "freshness-corroboration" / "scripts"
for _p in (_ROOT, _SCRIPTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from common.link_crawler import CrawlResult
from common.parse_html import parse

from checks.external_corroboration import check_external_corroboration

_ORG_HTML = """
<html><head><title>Acme Example</title>
<script type="application/ld+json">
{"@context": "https://schema.org", "@type": "Organization",
 "name": "Acme Example",
 "sameAs": ["https://www.linkedin.com/company/acme-example"]}
</script>
</head><body><p>Acme Example sells widgets.</p></body></html>
"""

_NO_ENTITY_HTML = "<html><head><title>No Entity Here</title></head><body>hi</body></html>"


def _crawl_result(html: str, seed: str = "https://acme-example.com") -> CrawlResult:
    page = parse(html, seed)
    return CrawlResult(seed=seed, pages={seed: page})


def test_no_search_fn_reports_the_gap_instead_of_staying_silent():
    """Previously a pure no-op. Changed deliberately: a report about AI
    citation must not let "we never looked off-site" live only in
    coverage.checks_skipped, where a reader scanning findings reads the
    absence as health. The check still performs no network call."""
    crawl_result = _crawl_result(_ORG_HTML)
    findings, counter = check_external_corroboration(crawl_result, None, counter_start=1)
    assert len(findings) == 1
    assert findings[0].severity == "info"
    assert findings[0].suggested_action.priority == "low"   # schema caps priority at low
    assert "not assessed" in findings[0].title
    assert counter == 2


def test_no_extractable_brand_name_is_a_noop():
    crawl_result = _crawl_result(_NO_ENTITY_HTML)

    def search_fn(query: str):
        raise AssertionError("search_fn must not be called when no brand name was extracted")

    findings, counter = check_external_corroboration(crawl_result, search_fn, counter_start=1)
    assert findings == []
    assert counter == 1


def test_zero_independent_domains_is_high_severity():
    crawl_result = _crawl_result(_ORG_HTML)

    def search_fn(query: str):
        assert query == '"Acme Example"'
        return [{"url": "https://acme-example.com/about", "title": "", "snippet": ""}]

    findings, counter = check_external_corroboration(crawl_result, search_fn, counter_start=1)
    assert len(findings) == 1
    assert findings[0].severity == "high"
    assert findings[0].id == "F-001"
    assert counter == 2


def test_sameas_not_corroborated_is_medium_severity():
    crawl_result = _crawl_result(_ORG_HTML)

    def search_fn(query: str):
        return [{"url": "https://independent-directory.example/acme", "title": "", "snippet": ""}]

    findings, counter = check_external_corroboration(crawl_result, search_fn, counter_start=1)
    assert len(findings) == 1
    assert findings[0].severity == "medium"
    assert "linkedin.com" in findings[0].evidence


def test_corroborated_and_sameas_overlap_produces_no_finding():
    crawl_result = _crawl_result(_ORG_HTML)

    def search_fn(query: str):
        return [{"url": "https://www.linkedin.com/company/acme-example", "title": "", "snippet": ""}]

    findings, counter = check_external_corroboration(crawl_result, search_fn, counter_start=1)
    assert findings == []
    assert counter == 1


def test_empty_provider_result_emits_no_finding():
    """A provider that returns nothing must not become a "nothing corroborates
    this brand" finding. Zero results is indistinguishable from a blocked,
    rate-limited or misconfigured provider, so it is absence of evidence, not
    evidence of absence. Getting this backwards fired a false `high` finding on
    every failed lookup."""
    crawl_result = _crawl_result(_ORG_HTML)
    findings, counter = check_external_corroboration(
        crawl_result, lambda q: [], counter_start=1)
    assert findings == []
    assert counter == 1


def test_search_fn_exception_degrades_to_no_findings():
    crawl_result = _crawl_result(_ORG_HTML)

    def broken_search_fn(query: str):
        raise ConnectionError("provider unreachable")

    findings, counter = check_external_corroboration(crawl_result, broken_search_fn, counter_start=1)
    assert findings == []
    assert counter == 1
