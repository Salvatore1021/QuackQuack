"""Crawlability detector: can a crawler reach and index the site at all?

Three failure modes are checked, each with a distinct severity because their
blast radius differs:

* **Site-wide robots block** - the seed URL is disallowed. Nothing else runs
  matters; the site is invisible to any crawler that respects robots. Critical.
* **`noindex` on high-value templates** - the page is reachable but the site
  explicitly asks it not to be indexed. Usually a leftover from staging. High.
* **Missing or mismatched canonical** - the page is indexable but its canonical
  tag either does not exist or points somewhere else, so an assistant can quote
  from a duplicate URL rather than the authoritative one. Medium.

Robots enforcement itself is handled by ``common/fetch.py``; this check turns
what it observed into report findings.
"""
from __future__ import annotations

from typing import Iterable
from urllib.parse import urlparse

from common.fetch import Fetcher
from common.link_crawler import CrawlResult
from common.schema import Finding, Report, SuggestedAction

__all__ = ["check_crawlability"]

#: Templates with fewer sampled pages than this are not evidence of a
#: template-wide canonical problem, so canonical findings are suppressed for
#: them. A single missing canonical on a one-page sample proves nothing.
_MIN_TEMPLATE_SAMPLE = 2


def _canonicals_disagree(page_url: str, canonical: str) -> bool:
    """Whether a canonical points somewhere structurally different from the page.

    Ignores trailing-slash and http/https differences - those are usually
    normalisation, not a real drift. What counts as a mismatch is a different
    path or a different host.
    """
    if not canonical:
        return False
    page = urlparse(page_url)
    can = urlparse(canonical)
    if page.netloc.lower() != can.netloc.lower():
        return True
    return page.path.rstrip("/") != can.path.rstrip("/")


def check_crawlability(
    crawl_result: CrawlResult,
    fetcher: Fetcher,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    """Return (findings, next_counter). Counter chaining lets the orchestrator
    keep ids globally unique across all checks in one skill run."""
    findings: list[Finding] = []
    counter = counter_start

    # -- Site-wide robots block ------------------------------------------------
    seed_policy = fetcher.robots_for(crawl_result.seed)
    if not seed_policy.allows(crawl_result.seed, fetcher.user_agent):
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Site-wide crawl block: robots.txt disallows the seed URL",
            severity="critical",
            evidence=(
                f"robots.txt at {seed_policy.origin}/robots.txt disallows "
                f"{crawl_result.seed} for User-agent {fetcher.user_agent!r}. "
                f"No compliant crawler will fetch the site."
            ),
            suggested_action=SuggestedAction(
                summary="Remove the Disallow rule that blocks the site's public pages.",
                priority="critical",
                details=(
                    "Edit robots.txt. Replace any 'Disallow: /' under a broad "
                    "User-agent (e.g. '*') with per-path rules for what really "
                    "should stay private ('Disallow: /admin/', '/checkout/'). "
                    "Add 'Sitemap: https://<host>/sitemap.xml' while you are there."
                ),
                effort="quick-win",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=(crawl_result.seed,),
        ))
        counter += 1

    # -- noindex on fetched pages ---------------------------------------------
    noindexed = sorted(
        p.url for p in crawl_result.pages.values()
        if "noindex" in (p.meta_robots or "")
    )
    if noindexed:
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Pages ask crawlers not to index them (meta robots noindex)",
            severity="high",
            evidence=(
                f"{len(noindexed)}/{len(crawl_result.pages)} fetched pages carry "
                f"a meta robots tag containing 'noindex'. Examples: "
                f"{', '.join(noindexed[:3])}."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Remove 'noindex' from meta robots on any page meant to appear "
                    "in search results. Often a leftover from staging or a template default."
                ),
                priority="high",
                details=(
                    "Look for '<meta name=\"robots\" content=\"noindex\">' in the "
                    "affected templates and remove it, or change to 'index,follow' "
                    "if the template defaults its meta robots to something restrictive."
                ),
                effort="quick-win",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=tuple(noindexed[:10]),
        ))
        counter += 1

    # -- Missing canonical (majority of a template) ----------------------------
    by_template = crawl_result.fetched_by_template()
    for template, pages in by_template.items():
        if len(pages) < _MIN_TEMPLATE_SAMPLE:
            continue
        missing = [p for p in pages if not p.canonical]
        if len(missing) / len(pages) >= 0.5:
            findings.append(Finding(
                id=Report.finding_id(counter),
                title=f"Template {template} has no canonical URL",
                severity="medium",
                evidence=(
                    f"{len(missing)}/{len(pages)} sampled pages on template "
                    f"{template!r} carry no <link rel=canonical>. An assistant "
                    f"citing a tracking-parameter or campaign variant would have "
                    f"no signal pointing back to the authoritative URL."
                ),
                suggested_action=SuggestedAction(
                    summary=(
                        "Emit a self-referential <link rel=canonical> on every "
                        "page in this template, pointing at the clean URL."
                    ),
                    priority="medium",
                    details=(
                        "Add to the <head> of the template:\n"
                        "  <link rel=\"canonical\" href=\"https://<host><path-without-tracking-params>\" />\n"
                        "Server-render it so the URL uses the request's canonical path, "
                        "not the raw request URL."
                    ),
                    effort="template-change",
                ),
                category="discoverability",
                source_skill="crawl-render-audit",
                affected_urls=tuple(p.url for p in missing[:10]),
            ))
            counter += 1

    # -- Canonical points elsewhere -------------------------------------------
    drifted = [
        p for p in crawl_result.pages.values()
        if p.canonical and _canonicals_disagree(p.url, p.canonical)
    ]
    if drifted:
        sample = ", ".join(f"{p.url} -> {p.canonical}" for p in drifted[:3])
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Pages canonicalise to a different URL",
            severity="medium",
            evidence=(
                f"{len(drifted)}/{len(crawl_result.pages)} fetched pages declare "
                f"a canonical pointing to a different path or host. Samples: {sample}."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Verify each canonical target is intentional. Accidental cross-canonical "
                    "consolidation makes a page invisible to indexers even though it exists."
                ),
                priority="medium",
                effort="template-change",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=tuple(p.url for p in drifted[:10]),
        ))
        counter += 1

    return findings, counter
