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

import re
from urllib.parse import urlparse

from common.fetch import BROWSER_PROBE_USER_AGENT, Fetcher
from common.link_crawler import CrawlResult
from common.outcomes import FAIL, INSUFFICIENT_EVIDENCE, PASS, CheckOutcome
from common.schema import Finding, Report, SuggestedAction

__all__ = ["check_crawlability"]

_CHECK = "crawlability"

#: Templates with fewer sampled pages than this are not evidence of a
#: template-wide canonical problem, so canonical findings are suppressed for
#: them. A single missing canonical on a one-page sample proves nothing.
_MIN_TEMPLATE_SAMPLE = 2

#: Crawlers that feed AI answer engines, and what blocking each one costs.
#: Checked separately from the generic crawl block above because a site can be
#: perfectly crawlable by Googlebot - and rank well - while being invisible to
#: every assistant that would otherwise cite it. That asymmetry is exactly the
#: failure this marketplace exists to find, and no generic robots check sees it.
AI_CRAWLER_AGENTS: dict[str, str] = {
    "GPTBot": "OpenAI crawler (ChatGPT retrieval and training corpus)",
    "OAI-SearchBot": "OpenAI index behind ChatGPT Search citations",
    "ChatGPT-User": "ChatGPT fetching a page live on a user's behalf",
    "ClaudeBot": "Anthropic crawler (Claude retrieval corpus)",
    "anthropic-ai": "legacy Anthropic crawler token",
    "Claude-Web": "Claude live page fetch",
    "PerplexityBot": "Perplexity index behind its citations",
    "Perplexity-User": "Perplexity fetching a page live on a user's behalf",
    "Google-Extended": "opt-out token for Gemini grounding and AI Overviews",
    "Applebot-Extended": "Apple Intelligence corpus",
    "Amazonbot": "Alexa / Rufus answer surfaces",
    "Bytespider": "ByteDance / Doubao crawler",
    "meta-externalagent": "Meta AI crawler",
    "CCBot": "Common Crawl - the upstream corpus for many assistants",
    "cohere-ai": "Cohere crawler",
    "YouBot": "You.com answer engine",
}

#: Blocking any one of these removes the site from a major assistant's citable
#: index outright. Blocking all of them is a site-wide AI invisibility problem
#: of the same order as a robots.txt crawl block, so it is scored `critical`.
_CITATION_CRITICAL = ("GPTBot", "OAI-SearchBot", "ClaudeBot", "PerplexityBot", "Google-Extended")


#: HTTP statuses that mean "the server decided not to serve you", as opposed
#: to "this page does not exist". A 404 is about the URL; these are about the
#: client.
_BLOCKING_STATUSES = (401, 403, 429)

_ERROR_STATUS_RE = re.compile(r"^(?P<url>\S+?): HTTP (?P<status>\d{3})$")


def _blocked_by_status(errors: list[str]) -> list[tuple[str, int]]:
    """Pull (url, status) pairs out of CrawlResult.errors for refusals.

    ``link_crawler`` records failures as ``"<url>: HTTP <status>"`` (or a
    free-text error string, which this deliberately ignores - a DNS failure is
    not evidence about how the server treats clients).
    """
    out: list[tuple[str, int]] = []
    for entry in errors:
        match = _ERROR_STATUS_RE.match(entry.strip())
        if not match:
            continue
        status = int(match.group("status"))
        if status in _BLOCKING_STATUSES:
            out.append((match.group("url"), status))
    return out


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

    # -- AI answer-engine crawler directives ----------------------------------
    # Only meaningful when the generic crawler IS allowed: if robots blocks
    # everyone, the critical finding above already says so and this would be a
    # duplicate. What this isolates is the asymmetric case - Googlebot welcome,
    # assistant crawlers turned away - which is invisible to a generic robots
    # check and produces exactly the symptom of ranking in search while never
    # being cited by an assistant.
    if seed_policy.unreadable:
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="ai_crawler_block", status=INSUFFICIENT_EVIDENCE,
            detail=(
                f"robots.txt at {seed_policy.origin}/robots.txt could not be read; "
                f"cannot determine AI crawler permissions."
            ),
            scope="site", source_skill="crawl-render-audit",
        ))
    elif seed_policy.allows(crawl_result.seed, fetcher.user_agent):
        blocked = [
            agent for agent in AI_CRAWLER_AGENTS
            if not seed_policy.allows(crawl_result.seed, agent)
        ]
        if blocked:
            critical_blocked = [a for a in _CITATION_CRITICAL if a in blocked]
            all_critical_blocked = len(critical_blocked) == len(_CITATION_CRITICAL)
            # Tiering is calibrated against research/access_screen.csv, a screen
            # of all 266 domains in the Tier A corpus. Blocking *every*
            # citation-critical agent occurred on 3/65 ignored domains and
            # 0/150 cited ones - a clean separation, so `critical`. Blocking
            # only secondary agents (Bytespider, CCBot and similar) occurred on
            # 20.7% of *cited* domains, slightly more often than on ignored
            # ones, so it demonstrably does not prevent citation and is scored
            # `low`. Scoring that `high` would have raised a false alarm on one
            # in five healthy sites.
            if all_critical_blocked:
                severity, tier_note = "critical", (
                    "Every crawler that feeds a major assistant's citable index "
                    "is refused, so the site cannot be cited by any of them."
                )
                title = "robots.txt blocks every major AI answer-engine crawler"
            elif critical_blocked:
                severity, tier_note = "high", (
                    f"{len(critical_blocked)} of the "
                    f"{len(_CITATION_CRITICAL)} crawlers that feed major "
                    f"assistants' citable indexes are refused "
                    f"({', '.join(critical_blocked)}), so those assistants "
                    f"specifically cannot cite the site."
                )
                title = "robots.txt blocks crawlers that feed major AI assistants"
            else:
                severity, tier_note = "low", (
                    "Only secondary AI crawlers are refused; every crawler that "
                    "feeds a major assistant's citable index is still allowed. "
                    "Measured across the field corpus, 20.7% of pages assistants "
                    "actually cited carry a block like this, so on its own it "
                    "does not prevent citation - it is recorded for awareness, "
                    "not as a defect to fix."
                )
                title = "robots.txt blocks some secondary AI crawlers"
            detail_list = ", ".join(f"{a} ({AI_CRAWLER_AGENTS[a]})" for a in blocked)
            finding_id = Report.finding_id(counter)
            findings.append(Finding(
                id=finding_id,
                title=title,
                severity=severity,
                evidence=(
                    f"robots.txt at {seed_policy.origin}/robots.txt allows the "
                    f"generic crawler on {crawl_result.seed} but disallows "
                    f"{len(blocked)} AI crawler(s): {detail_list}. {tier_note}"
                ),
                suggested_action=SuggestedAction(
                    summary=(
                        "No action needed for citation by the major assistants; "
                        "confirm the secondary-crawler block was intentional."
                        if severity == "low" else
                        "Decide deliberately which AI crawlers may read the site, "
                        "and remove the Disallow rules for the ones whose "
                        "assistants you want to be cited by."
                    ),
                    priority=severity,
                    details=(
                        "Each of these is opted out by name in robots.txt, so the "
                        "block is a choice someone made - sometimes a platform "
                        "default rather than a business decision. To be citable by "
                        "ChatGPT, Claude, Perplexity and Gemini respectively, the "
                        "groups that must not disallow your public pages are "
                        "GPTBot / OAI-SearchBot, ClaudeBot, PerplexityBot, and "
                        "Google-Extended. Note Google-Extended does not affect "
                        "ordinary Google Search ranking at all - it only controls "
                        "Gemini grounding and AI Overviews, so blocking it costs "
                        "AI visibility and buys nothing in classic SEO. If the "
                        "intent was to protect paid or private content, scope the "
                        "Disallow to those paths instead of the whole site."
                    ),
                    effort="quick-win",
                ),
                category="discoverability",
                source_skill="crawl-render-audit",
                affected_urls=(f"{seed_policy.origin}/robots.txt",),
            ))
            counter += 1
            outcomes.append(CheckOutcome(
                check=_CHECK, condition="ai_crawler_block", status=FAIL,
                detail=findings[-1].evidence, scope="site",
                finding_id=finding_id, source_skill="crawl-render-audit",
            ))
        else:
            outcomes.append(CheckOutcome(
                check=_CHECK, condition="ai_crawler_block", status=PASS,
                detail=(
                    f"none of the {len(AI_CRAWLER_AGENTS)} known AI answer-engine "
                    f"crawlers is disallowed on the seed URL by "
                    f"{seed_policy.origin}/robots.txt."
                ),
                scope="site", source_skill="crawl-render-audit",
            ))

    # -- server refuses non-browser clients ------------------------------------
    # robots.txt states a policy; an edge WAF decides what is actually served,
    # and the two can disagree silently. A site whose robots.txt blocks nothing
    # can still answer 403 to every client that does not look like a browser,
    # which is invisible to the robots checks above. Measured in the field on
    # bajajfinserv.in and forestessentialsindia.com - see research/findings.md.
    blocked = _blocked_by_status(crawl_result.errors)
    if not blocked:
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="bot_hostile_edge", status=PASS,
            detail=(
                f"no sampled URL was refused with {_BLOCKING_STATUSES}; the "
                f"origin served this crawler normally."
            ),
            scope="site", source_skill="crawl-render-audit",
        ))
    else:
        sample_url, sample_status = blocked[0]
        browser_status = fetcher.probe_status(
            sample_url, user_agent=BROWSER_PROBE_USER_AGENT
        )
        if browser_status is None:
            outcomes.append(CheckOutcome(
                check=_CHECK, condition="bot_hostile_edge", status=INSUFFICIENT_EVIDENCE,
                detail=(
                    f"{len(blocked)} URL(s) were refused, but the browser "
                    f"comparison request could not be made (robots, budget or "
                    f"network); cannot attribute the refusal to client type."
                ),
                scope="site", source_skill="crawl-render-audit",
            ))
        elif 200 <= browser_status < 300:
            finding_id = Report.finding_id(counter)
            findings.append(Finding(
                id=finding_id,
                title="Server refuses automated clients while serving browsers normally",
                severity="high",
                evidence=(
                    f"{len(blocked)} sampled URL(s) were refused with HTTP "
                    f"{sorted({s for _, s in blocked})}. Re-requesting "
                    f"{sample_url} with a mainstream desktop browser "
                    f"User-Agent returned HTTP {browser_status}, so the refusal "
                    f"tracks the client rather than the URL. robots.txt is not "
                    f"the control here - an edge/WAF rule is - so the pages read "
                    f"as available to a policy check while being unreadable to "
                    f"every non-browser fetcher, including the on-demand fetches "
                    f"assistants make when a user pastes a link."
                ),
                suggested_action=SuggestedAction(
                    summary=(
                        "Allow well-behaved automated clients through the WAF or "
                        "bot-protection rule for public content, and express any "
                        "real restriction in robots.txt instead."
                    ),
                    priority="high",
                    details=(
                        "Bot-protection defaults (Cloudflare Bot Fight Mode, "
                        "'block non-browser user agents' WAF rules, aggressive "
                        "rate limits) commonly refuse anything without a browser "
                        "User-Agent. Scope the rule to the paths that genuinely "
                        "need it - checkout, account, admin - and let public "
                        "product, article and landing pages through. Verified "
                        "crawlers from the major assistants publish IP ranges and "
                        "reverse-DNS records that can be allowlisted explicitly."
                    ),
                    effort="quick-win",
                ),
                category="discoverability",
                source_skill="crawl-render-audit",
                affected_urls=tuple(u for u, _ in blocked[:10]),
            ))
            counter += 1
            outcomes.append(CheckOutcome(
                check=_CHECK, condition="bot_hostile_edge", status=FAIL,
                detail=findings[-1].evidence, scope="site",
                finding_id=finding_id, source_skill="crawl-render-audit",
            ))
        else:
            outcomes.append(CheckOutcome(
                check=_CHECK, condition="bot_hostile_edge", status=PASS,
                detail=(
                    f"{len(blocked)} URL(s) were refused, but a browser "
                    f"User-Agent also received HTTP {browser_status} for "
                    f"{sample_url}; the refusal is not client-type specific."
                ),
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
