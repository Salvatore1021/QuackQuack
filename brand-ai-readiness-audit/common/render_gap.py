"""Cross-skill helper: which templates already have an open render-gap or
JS-dependent-content finding from crawl-render-audit.

engagement-audit's ``content_end_orphaning`` and ``visible_wayfinding``
checks read the same DOM ``crawl-render-audit`` already scored - raw HTML by
default, the Playwright-rendered DOM after a ``--render`` pass. If
``crawl-render-audit`` already flagged a template as a JS shell, "no related
content" or "no visible breadcrumb" observed on that same raw HTML is not an
independent engagement defect; it is the same missing-content root cause
counted twice. See ``skills/engagement-audit/references/cross-skill-render-gap.md``
and ``skills/crawl-render-audit/references/cross-skill-render-gap.md`` for
the full contract this function implements.
"""
from __future__ import annotations

from typing import Iterable

from .link_crawler import CrawlResult
from .schema import Finding

__all__ = ["render_gapped_templates"]

#: Titles that indicate a site-wide (or crawl-wide-majority) render gap, so
#: every known template is treated as affected rather than trying to parse
#: which templates a page-majority check happened to sample.
_SITE_WIDE_TITLES = frozenset({
    "Site-wide render gap: raw HTML carries almost no readable text on any sampled page",
    "Content is assembled client-side: raw HTML is empty, rendered HTML is full",
})

#: Prefix of the per-template render_gap finding title, e.g.
#: "Render gap on template /product/: raw HTML carries little readable text".
_TEMPLATE_TITLE_PREFIX = "Render gap on template "


def render_gapped_templates(
    discoverability_findings: Iterable[Finding],
    crawl_result: CrawlResult,
) -> dict[str, str]:
    """Templates for which a raw-HTML engagement check would be redundant.

    Returns ``{template: finding_title}`` rather than a bare set so a
    deferring engagement check can cite the specific crawl-render-audit
    finding it is standing down for, not just the fact that one exists.
    Membership (``template in render_gapped_templates(...)``) works exactly
    like a set would.

    Reads only ``source_skill``, ``title``, and ``affected_urls`` off each
    finding - the same public fields every skill already emits - so this
    has no dependency on crawl-render-audit's internals beyond its finding
    titles, which is the documented contract in cross-skill-render-gap.md.
    """
    by_template: dict[str, str] = {}
    for finding in discoverability_findings:
        if finding.source_skill != "crawl-render-audit":
            continue
        if finding.title in _SITE_WIDE_TITLES:
            for template in crawl_result.template_members():
                by_template.setdefault(template, finding.title)
            continue
        if finding.title.startswith(_TEMPLATE_TITLE_PREFIX):
            for url in finding.affected_urls:
                template = crawl_result.templates.get(url, "/")
                by_template.setdefault(template, finding.title)
    return by_template
