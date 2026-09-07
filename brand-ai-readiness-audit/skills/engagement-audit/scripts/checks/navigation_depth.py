"""Navigation-depth detector: are commercially important templates too deep in
the site for a visitor to reach without help?

Every extra click is a drop-off. When the crawl finds that a whole template
lives at click depth 3+ from the homepage, that template's page views are
disproportionately arrivals from search or assistants - and if those visitors
have to click twice more to find the next step, most will not.

One failure mode: **template only reachable at depth >= 3**. Medium.
Note: sitemap-only URLs are recorded with depth -1 (unknown depth) and are
excluded from this check - the seed-relative depth model does not apply to
them.
"""
from __future__ import annotations

from common.link_crawler import CrawlResult
from common.schema import Finding, Report, SuggestedAction

__all__ = ["check_navigation_depth"]

#: Depth beyond which a template is treated as deep-buried. 3 chosen to match
#: budget.max_depth default - a page the crawler could not reach in three hops
#: from the homepage is a page a visitor has to work for.
_DEEP_DEPTH = 3


def check_navigation_depth(
    crawl_result: CrawlResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    if not crawl_result.pages:
        return findings, counter

    deep_by_template: dict[str, list[str]] = {}
    for url in crawl_result.pages:
        depth = crawl_result.depth.get(url, 0)
        if depth >= _DEEP_DEPTH:
            template = crawl_result.templates.get(url, "/")
            deep_by_template.setdefault(template, []).append(url)

    by_template_all = crawl_result.fetched_by_template()
    for template, urls in deep_by_template.items():
        min_depth = min(crawl_result.depth[u] for u in urls)
        total_in_template = len(by_template_all.get(template, urls))
        sample = ", ".join(sorted(urls)[:3])
        findings.append(Finding(
            id=Report.finding_id(counter),
            title=f"Template {template} sits {min_depth}+ clicks from the homepage",
            severity="medium",
            evidence=(
                f"{len(urls)}/{total_in_template} sampled pages on template "
                f"{template!r} sit at click depth {min_depth} or greater from "
                f"the homepage (crawl_result.depth). Examples: {sample}. "
                f"Visitors arriving directly to a page in this template have "
                f"to click that far back before they can navigate anywhere "
                f"useful."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Add a shortcut into this template from the primary "
                    "navigation or a homepage module - a category link, a "
                    "featured item, a search entry point."
                ),
                priority="medium",
                effort="template-change",
            ),
            category="engagement",
            source_skill="engagement-audit",
            affected_urls=tuple(sorted(urls)[:10]),
        ))
        counter += 1

    return findings, counter
