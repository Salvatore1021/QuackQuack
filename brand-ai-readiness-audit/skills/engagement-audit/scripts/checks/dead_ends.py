"""Dead-ends detector: does a page offer somewhere else to go?

A page arrived at from an assistant answer is a landing page in the truest
sense - the visitor has zero prior context. If that page has few internal
links out and no obvious next step, the visit ends there. This check finds
pages that structurally offer nothing beyond the current view.

One failure mode:

* **Templates with pages carrying very few internal links** - fewer than 5
  outbound links to the same site, averaged across the template. Medium.

The threshold is deliberately generous (fewer than 5): every real site's
header and footer produce more than that, so a page below 5 has either lost
its chrome to a rendering failure or was never given one.
"""
from __future__ import annotations

from common.link_crawler import CrawlResult
from common.schema import Finding, Report, SuggestedAction

__all__ = ["check_dead_ends"]

_MIN_INTERNAL_LINKS = 5
_MIN_TEMPLATE_SAMPLE = 2


def check_dead_ends(
    crawl_result: CrawlResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    if not crawl_result.pages:
        return findings, counter

    by_template = crawl_result.fetched_by_template()
    for template, pages in by_template.items():
        if len(pages) < _MIN_TEMPLATE_SAMPLE:
            continue
        offenders = sorted(
            (p for p in pages if len(p.internal_links) < _MIN_INTERNAL_LINKS),
            key=lambda p: len(p.internal_links),
        )
        if len(offenders) / len(pages) < 0.5:
            continue
        sample = ", ".join(f"{p.url} ({len(p.internal_links)} links)" for p in offenders[:3])
        findings.append(Finding(
            id=Report.finding_id(counter),
            title=f"Template {template} offers few onward links",
            severity="medium",
            evidence=(
                f"{len(offenders)}/{len(pages)} sampled pages on template "
                f"{template!r} carry fewer than {_MIN_INTERNAL_LINKS} internal "
                f"links. Samples: {sample}. Visitors arriving from an assistant "
                f"have no obvious next step."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Add a related-items module, a persistent header/footer "
                    "navigation, or in-body links to relevant sections."
                ),
                priority="medium",
                effort="template-change",
            ),
            category="engagement",
            source_skill="engagement-audit",
            affected_urls=tuple(p.url for p in offenders[:10]),
        ))
        counter += 1

    return findings, counter
