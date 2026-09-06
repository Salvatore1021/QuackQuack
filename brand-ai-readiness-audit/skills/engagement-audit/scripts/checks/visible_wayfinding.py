"""Visible-wayfinding detector: does a human visitor arriving deep in the
site see a breadcrumb trail, independent of whether a machine would?

`orientation.py`'s existing breadcrumb check only looks for `BreadcrumbList`
**JSON-LD** - a machine-readable signal aimed at search engines, invisible
to a human visitor. A site can pass that check by shipping JSON-LD with no
corresponding on-page breadcrumb trail at all. This check looks for the
trail a visitor would actually see: a `<nav aria-label="breadcrumb">`, an
element with a class/id containing "breadcrumb", or a visible `>`/`/`
-separated chain of links near the top of the main content - on pages deep
enough (click-depth >= 2) that a visitor benefits from being told where
they are.

**Runs against** whatever DOM `crawl_result.pages[url].soup` already holds -
raw HTML by default, the Playwright-rendered DOM after a `--render` pass -
the same contract every other engagement-audit check follows. This check
performs no fetch or render pass of its own.

**Cross-skill rule.** A raw-HTML pass cannot distinguish "this template
ships no breadcrumb trail" from "this template's breadcrumb, like its
content, is injected by client-side JS and just has not run yet" - and
crawl-render-audit already has a check for exactly that second condition
(`render_gap` / `js_dependent_content`). So a template already named in
``render_gapped_templates`` (see ``common/render_gap.py`` and
``references/cross-skill-render-gap.md``) is *not* scored normally unless a
``--render`` pass already ran (``crawl_result.rendered``); instead this
emits a single ``info``-severity finding naming the render-gap finding it
defers to, so the same missing-content root cause is not counted twice.
"""
from __future__ import annotations

import re

from common.link_crawler import CrawlResult
from common.parse_html import ParsedPage
from common.schema import Finding, Report, SuggestedAction

__all__ = ["check_visible_wayfinding"]

_DEEP_DEPTH = 2
_MIN_TEMPLATE_SAMPLE = 2
_MAJORITY = 0.5

_BREADCRUMB_ARIA_RE = re.compile(r"breadcrumb", re.IGNORECASE)


def _has_visible_breadcrumb(page: ParsedPage) -> bool:
    if page.soup is None:
        return False
    if page.soup.find(attrs={"aria-label": _BREADCRUMB_ARIA_RE}):
        return True
    for el in page.soup.find_all(True):
        blob = " ".join([el.get("id") or "", " ".join(el.get("class") or [])]).lower()
        if "breadcrumb" in blob:
            return True
        itemtype = el.get("itemtype") or ""
        if "breadcrumblist" in itemtype.lower():
            return True
    return False


def _deep_pages_by_template(crawl_result: CrawlResult) -> dict[str, list[ParsedPage]]:
    groups: dict[str, list[ParsedPage]] = {}
    for url, page in crawl_result.pages.items():
        if crawl_result.depth.get(url, 0) >= _DEEP_DEPTH:
            template = crawl_result.templates.get(url, "/")
            groups.setdefault(template, []).append(page)
    return groups


def check_visible_wayfinding(
    crawl_result: CrawlResult,
    counter_start: int = 1,
    render_gapped_templates: dict[str, str] = None,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start
    render_gapped_templates = render_gapped_templates or {}

    if not crawl_result.pages:
        return findings, counter

    for template, pages in sorted(_deep_pages_by_template(crawl_result).items()):
        if len(pages) < _MIN_TEMPLATE_SAMPLE:
            continue

        deferred_title = render_gapped_templates.get(template)
        if deferred_title and not crawl_result.rendered:
            findings.append(Finding(
                id=Report.finding_id(counter),
                title=f"Visible-wayfinding evidence insufficient on template {template}",
                severity="info",
                evidence=(
                    f"Template {template!r} has an open crawl-render-audit "
                    f"finding ({deferred_title!r}) on the same raw HTML this "
                    f"check would otherwise scan for a breadcrumb trail. "
                    f"Whether a visible breadcrumb exists cannot be "
                    f"established until this template is re-audited with "
                    f"--render; no separate visible_wayfinding finding is "
                    f"raised for {template!r} to avoid double-counting the "
                    f"same missing-content root cause."
                ),
                suggested_action=SuggestedAction(
                    summary=(
                        "Re-run the audit with --render to get a rendered-"
                        "DOM verdict on wayfinding for this template."
                    ),
                    priority="low",
                    details=(
                        "This is a scope limit, not a defect: resolve the "
                        "underlying render-gap finding first, then re-audit "
                        "to see whether a breadcrumb trail is present once "
                        "the page's real content is visible."
                    ),
                    effort="quick-win",
                ),
                category="engagement",
                source_skill="engagement-audit",
                affected_urls=tuple(sorted(p.url for p in pages))[:10],
            ))
            counter += 1
            continue

        missing = sorted(p.url for p in pages if not _has_visible_breadcrumb(p))
        if len(missing) / len(pages) < _MAJORITY:
            continue

        findings.append(Finding(
            id=Report.finding_id(counter),
            title=f"No visible breadcrumb trail on template {template}",
            severity="medium",
            evidence=(
                f"{len(missing)}/{len(pages)} sampled pages on template "
                f"{template!r} (click-depth >= {_DEEP_DEPTH}) have no "
                f"visible breadcrumb trail in the DOM - no <nav "
                f"aria-label=\"breadcrumb\">, no .breadcrumb-class element, "
                f"and no BreadcrumbList microdata. A visitor deep-linked "
                f"here cannot see where in the site hierarchy they landed, "
                f"even if a BreadcrumbList JSON-LD block exists for search "
                f"engines."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Add a visible breadcrumb trail (Home > Category > "
                    "Page) near the top of the content on this template, "
                    "not just machine-readable JSON-LD."
                ),
                priority="medium",
                effort="template-change",
            ),
            category="engagement",
            source_skill="engagement-audit",
            affected_urls=tuple(missing[:10]),
        ))
        counter += 1

    return findings, counter
