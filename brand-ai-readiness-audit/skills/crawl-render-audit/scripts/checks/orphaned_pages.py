"""Orphaned-pages detector: which sitemap URLs are unreachable via internal links?

An orphaned page exists (declared in the sitemap, fetchable directly, indexed
by search engines) but no other page on the site links to it. AI assistants
that discover pages by walking the link graph - and most do, at least in
part - never reach an orphan. Traffic to it only comes from search results
or direct backlinks.

The Crawler already gives this away for free: the breadth-first walk records
``depth[url] >= 0`` for pages reached by following links, and
``depth[url] == -1`` for pages fetched only during the sitemap-fill phase
because no link walked to them. A high share of sitemap-fill-only pages in
the fetched sample is orphaning at scale.

One failure mode:

* **Orphaned templates** - a template's sampled pages are majority
  sitemap-fill-only, and the template represents a meaningful chunk of the
  crawl. Medium.
"""
from __future__ import annotations

from common.link_crawler import CrawlResult
from common.schema import Finding, Report, SuggestedAction

__all__ = ["check_orphaned_pages"]

_MIN_TEMPLATE_SAMPLE = 2
_MAJORITY = 0.5


def check_orphaned_pages(
    crawl_result: CrawlResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    if not crawl_result.pages:
        return findings, counter

    by_template = crawl_result.fetched_by_template()
    orphan_templates: list[tuple[str, list[str], int]] = []

    for template, pages in by_template.items():
        if len(pages) < _MIN_TEMPLATE_SAMPLE:
            continue
        orphans = [p for p in pages if crawl_result.depth.get(p.url, 0) < 0]
        if len(orphans) / len(pages) >= _MAJORITY:
            orphan_templates.append((template, sorted(p.url for p in orphans), len(pages)))

    for template, urls, sampled in orphan_templates:
        sample = ", ".join(urls[:3])
        findings.append(Finding(
            id=Report.finding_id(counter),
            title=f"Template {template} is orphaned: pages exist only in the sitemap, not the link graph",
            severity="medium",
            evidence=(
                f"{len(urls)}/{sampled} sampled pages on template {template!r} "
                f"were reached only through the sitemap during crawl "
                f"(crawl_result.depth == -1) - no internal link on the site "
                f"points to them. Examples: {sample}. AI assistants that "
                f"discover pages by walking internal links will never surface "
                f"these."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Add navigation links from a hub page (a category listing, "
                    "a related-items module, the primary nav) into every page "
                    "in this template."
                ),
                priority="medium",
                details=(
                    "Concretely: pick a page users already reach (homepage, "
                    "category listing, top blog post) and add a section that "
                    "links to the orphaned template. Even one inbound link per "
                    "orphan closes the gap for link-walking crawlers."
                ),
                effort="template-change",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=tuple(urls[:10]),
        ))
        counter += 1

    return findings, counter
