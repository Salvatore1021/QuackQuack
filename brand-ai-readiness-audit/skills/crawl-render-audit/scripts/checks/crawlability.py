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

Every condition evaluated here also produces a ``CheckOutcome`` in exactly
one of FAIL/PASS/INSUFFICIENT_EVIDENCE (see ``common/outcomes.py``) - in
particular, a robots.txt that could not be read at all (a 5xx or a network
error, per ``common.fetch.RobotsPolicy.unreadable``) is INSUFFICIENT_EVIDENCE,
never a FAIL: ``RobotsPolicy.allows()`` returns ``False`` by convention in
that case (assume-restricted is the safe default for *crawling* behavior),
but that is not the same thing as having confirmed a real Disallow rule, and
this check must not report a robots block it never actually observed.
"""
from __future__ import annotations

from urllib.parse import urlparse

from common.fetch import Fetcher
from common.link_crawler import CrawlResult
from common.outcomes import FAIL, INSUFFICIENT_EVIDENCE, PASS, CheckOutcome
from common.schema import Finding, Report, SuggestedAction

__all__ = ["check_crawlability"]

_CHECK = "crawlability"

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
) -> tuple[list[Finding], int, list[CheckOutcome]]:
    """Return (findings, next_counter, outcomes). Counter chaining lets the
    orchestrator keep ids globally unique across all checks in one skill run."""
    findings: list[Finding] = []
    outcomes: list[CheckOutcome] = []
    counter = counter_start

    # -- Site-wide robots block ------------------------------------------------
    seed_policy = fetcher.robots_for(crawl_result.seed)
    if seed_policy.unreadable:
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="robots_block", status=INSUFFICIENT_EVIDENCE,
            detail=(
                f"robots.txt at {seed_policy.origin}/robots.txt could not be "
                f"read (status={seed_policy.status}, error={seed_policy.fetch_error!r}); "
                f"cannot determine crawl permission."
            ),
            scope="site", source_skill="crawl-render-audit",
        ))
    elif not seed_policy.allows(crawl_result.seed, fetcher.user_agent):
        finding_id = Report.finding_id(counter)
        findings.append(Finding(
            id=finding_id,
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
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="robots_block", status=FAIL,
            detail=findings[-1].evidence, scope="site",
            finding_id=finding_id, source_skill="crawl-render-audit",
        ))
    else:
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="robots_block", status=PASS,
            detail=f"seed URL allowed by robots.txt at {seed_policy.origin}",
            scope="site", source_skill="crawl-render-audit",
        ))

    # -- noindex on fetched pages ---------------------------------------------
    if not crawl_result.pages:
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="noindex", status=INSUFFICIENT_EVIDENCE,
            detail="no pages fetched; cannot check for noindex.",
            scope="site", source_skill="crawl-render-audit",
        ))
    else:
        noindexed = sorted(
            p.url for p in crawl_result.pages.values()
            if "noindex" in (p.meta_robots or "")
        )
        if noindexed:
            finding_id = Report.finding_id(counter)
            findings.append(Finding(
                id=finding_id,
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
            outcomes.append(CheckOutcome(
                check=_CHECK, condition="noindex", status=FAIL,
                detail=findings[-1].evidence, scope="site",
                finding_id=finding_id, source_skill="crawl-render-audit",
            ))
        else:
            outcomes.append(CheckOutcome(
                check=_CHECK, condition="noindex", status=PASS,
                detail=f"0/{len(crawl_result.pages)} fetched pages carry a noindex directive.",
                scope="site", source_skill="crawl-render-audit",
            ))

    # -- Missing canonical (majority of a template) ----------------------------
    by_template = crawl_result.fetched_by_template()
    if not by_template:
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="canonical_missing", status=INSUFFICIENT_EVIDENCE,
            detail="no pages fetched; no templates to assess canonical coverage on.",
            scope="site", source_skill="crawl-render-audit",
        ))
    for template, pages in by_template.items():
        if len(pages) < _MIN_TEMPLATE_SAMPLE:
            outcomes.append(CheckOutcome(
                check=_CHECK, condition="canonical_missing", status=INSUFFICIENT_EVIDENCE,
                detail=(
                    f"only {len(pages)} sampled page(s) on template {template!r}, "
                    f"below the minimum {_MIN_TEMPLATE_SAMPLE} needed to assess "
                    f"template-wide canonical coverage."
                ),
                scope=f"template:{template}", source_skill="crawl-render-audit",
            ))
            continue
        missing = [p for p in pages if not p.canonical]
        if len(missing) / len(pages) >= 0.5:
            finding_id = Report.finding_id(counter)
            findings.append(Finding(
                id=finding_id,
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
            outcomes.append(CheckOutcome(
                check=_CHECK, condition="canonical_missing", status=FAIL,
                detail=findings[-1].evidence, scope=f"template:{template}",
                finding_id=finding_id, source_skill="crawl-render-audit",
            ))
        else:
            outcomes.append(CheckOutcome(
                check=_CHECK, condition="canonical_missing", status=PASS,
                detail=(
                    f"{len(pages) - len(missing)}/{len(pages)} sampled pages on "
                    f"template {template!r} carry a canonical tag."
                ),
                scope=f"template:{template}", source_skill="crawl-render-audit",
            ))

    # -- Canonical points elsewhere -------------------------------------------
    if not crawl_result.pages:
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="canonical_drift", status=INSUFFICIENT_EVIDENCE,
            detail="no pages fetched; cannot assess canonical drift.",
            scope="site", source_skill="crawl-render-audit",
        ))
    else:
        drifted = [
            p for p in crawl_result.pages.values()
            if p.canonical and _canonicals_disagree(p.url, p.canonical)
        ]
        if drifted:
            sample = ", ".join(f"{p.url} -> {p.canonical}" for p in drifted[:3])
            finding_id = Report.finding_id(counter)
            findings.append(Finding(
                id=finding_id,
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
            outcomes.append(CheckOutcome(
                check=_CHECK, condition="canonical_drift", status=FAIL,
                detail=findings[-1].evidence, scope="site",
                finding_id=finding_id, source_skill="crawl-render-audit",
            ))
        else:
            outcomes.append(CheckOutcome(
                check=_CHECK, condition="canonical_drift", status=PASS,
                detail=(
                    f"0/{len(crawl_result.pages)} fetched pages with a canonical "
                    f"tag show host/path drift."
                ),
                scope="site", source_skill="crawl-render-audit",
            ))

    return findings, counter, outcomes
