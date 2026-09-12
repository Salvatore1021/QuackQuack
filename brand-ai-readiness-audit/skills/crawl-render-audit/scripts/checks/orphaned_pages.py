"""Orphaned-pages detector: which sitemap URLs are unreachable via internal links?

An orphaned page exists (declared in the sitemap, fetchable directly, indexed
by search engines) but no other page on the site links to it. AI assistants
that discover pages by walking the link graph - and most do, at least in
part - never reach an orphan. Traffic to it only comes from search results
or direct backlinks.

The Crawler already gives this away for free: the breadth-first walk records
``depth[url] >= 0`` for pages reached by following links, and
``depth[url] == -1`` for pages fetched only during the sitemap-fill phase.

``depth == -1`` alone is **not** sufficient evidence of orphaning: the
breadth-first walk is capped at half the page budget, so most templates on a
site of any size carry depth -1 purely because the crawl stopped walking. A
page is only reported as orphaned when it is both unwalked *and* absent from
the internal link graph of every page actually fetched.

One failure mode:

* **Orphaned templates** - a template's sampled pages are majority
  sitemap-fill-only, and the template represents a meaningful chunk of the
  crawl. Medium.
"""
from __future__ import annotations

from common.link_crawler import CrawlResult, normalize_url
from common.schema import Finding, Report, SuggestedAction

__all__ = ["check_orphaned_pages"]

_MIN_TEMPLATE_SAMPLE = 2
_MAJORITY = 0.5



def _linked_targets(crawl_result: CrawlResult) -> set[str]:
    """Every internal URL that some fetched page actually links to.

    This is the correction for a false positive that fired on essentially every
    site audited. ``depth == -1`` means "the breadth-first walk did not reach
    this page", and the walk is capped at ``max_pages * nav_share`` - half the
    budget, so 7 pages at the default 15. On any site with more templates than
    that, most templates are sampled through sitemap fill and carry depth -1
    **by construction**, whether or not the site links to them.

    So depth alone cannot tell "nothing links here" from "our crawl ran out of
    budget before walking there". The link graph can: if any page we did fetch
    contains an anchor to the URL, it is not an orphan - it is simply unwalked.
    """
    targets: set[str] = set()
    for page in crawl_result.pages.values():
        for link in page.internal_links:
            try:
                targets.add(normalize_url(link.href, page.url))
            except Exception:
                continue
    return targets


def check_orphaned_pages(
    crawl_result: CrawlResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    if not crawl_result.pages:
        return findings, counter

    by_template = crawl_result.fetched_by_template()
    linked = _linked_targets(crawl_result)
    orphan_templates: list[tuple[str, list[str], int, int]] = []

    for template, pages in by_template.items():
        if len(pages) < _MIN_TEMPLATE_SAMPLE:
            continue
        unwalked = [p for p in pages if crawl_result.depth.get(p.url, 0) < 0]
        # Keep only the ones nothing on the site actually links to. The rest
        # were reachable and simply beyond the breadth-first budget.
        orphans = [p for p in unwalked if normalize_url(p.url) not in linked]
        merely_unwalked = len(unwalked) - len(orphans)
        if orphans and len(orphans) / len(pages) >= _MAJORITY:
            orphan_templates.append(
                (template, sorted(p.url for p in orphans), len(pages), merely_unwalked))

    for template, urls, sampled, merely_unwalked in orphan_templates:
        sample = ", ".join(urls[:3])
        findings.append(Finding(
            id=Report.finding_id(counter),
            title=f"Template {template} is orphaned: pages exist only in the sitemap, not the link graph",
            severity="medium",
            evidence=(
                f"{len(urls)}/{sampled} sampled pages on template {template!r} "
                f"were reached only through the sitemap, and no anchor on any "
                f"page fetched in this crawl points to them. Examples: {sample}. "
                f"AI assistants that discover pages by walking internal links "
                f"will never surface these."
                + (
                    f" ({merely_unwalked} further page(s) on this template were "
                    f"also sitemap-reached but ARE linked from a fetched page, "
                    f"so they are excluded - the breadth-first walk simply ran "
                    f"out of budget before reaching them.)"
                    if merely_unwalked else ""
                )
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
