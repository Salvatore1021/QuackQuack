"""External-corroboration detector: does the wider web independently repeat
this brand's identity, or does it exist only on its own domain?

Appendix D (Round 2): assistants trust a fact more when independent sources
repeat it, and a mistaken-identity collision is resolved by cross-checking
against a source other than the site itself. Every other check in this skill
reasons about what the site *declares about itself* (sameAs, dateModified);
this is the one check that looks off-site to see whether that declaration is
actually corroborated - or whether the brand is discoverable at all outside
its own domain.

This is deliberately the marketplace's one non-deterministic, best-effort
check, and it is off by default. ``run.py`` only calls it with real effect
when the caller supplies a ``search_fn`` - a bash-invoked Python script has no
live search capability of its own, and the shipped marketplace has zero SERP
vendor dependency (no API key, no new pip package), which is what keeps the
default audit deterministic and self-contained per the contest guardrails.
See ``references/external-corroboration.md`` for the interface an integrator
wires in and why it is dependency-injected rather than hard-coded.

Absent a ``search_fn`` this function is a no-op and ``run.py`` records the
honest skip, exactly as before - never a fabricated finding. When a
``search_fn`` *is* supplied, every finding's evidence discloses the query and
the timestamp, because the result is point-in-time and provider-dependent,
not the same byte-for-byte determinism the rest of the report guarantees.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, Optional, TypedDict
from urllib.parse import urlparse

from common.link_crawler import CrawlResult
from common.schema import Finding, Report, SuggestedAction
from common.structured_data import extract as extract_structured_data

__all__ = ["SearchHit", "SearchFn", "check_external_corroboration"]

_ENTITY_TYPES = ("Organization", "LocalBusiness", "Corporation", "Store",
                  "OnlineStore", "Restaurant")


class SearchHit(TypedDict):
    """One result from an injected search provider. See references/ for the
    full contract - only ``url`` is required by this check."""

    url: str
    title: str
    snippet: str


#: A callable the marketplace never implements itself: given a query string,
#: return whatever independent search results the caller's environment can
#: produce. Kept as a plain function type (not a class) so any adapter -
#: a SERP API wrapper, a host agent's own web-search tool, a cached fixture
#: for testing - satisfies it without importing anything from this skill.
SearchFn = Callable[[str], list[SearchHit]]


def _registrable_domain(url: str) -> str:
    host = (urlparse(url).netloc or url).lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host


def _entity_nodes(crawl_result: CrawlResult) -> list[dict]:
    nodes: list[dict] = []
    for page in crawl_result.pages.values():
        if page.soup is None:
            continue
        sd = extract_structured_data(page.soup)
        for entity_type in _ENTITY_TYPES:
            nodes.extend(sd.nodes_of_type(entity_type))
    return nodes


def _brand_name(crawl_result: CrawlResult) -> Optional[str]:
    for node in _entity_nodes(crawl_result):
        name = node.get("name")
        if isinstance(name, str) and name.strip():
            return name.strip()
    seed_page = crawl_result.pages.get(crawl_result.seed)
    if seed_page is not None and seed_page.title:
        return seed_page.title.strip()
    return None


def _same_as_domains(crawl_result: CrawlResult) -> set[str]:
    domains: set[str] = set()
    for node in _entity_nodes(crawl_result):
        raw = node.get("sameAs")
        urls = raw if isinstance(raw, list) else [raw] if isinstance(raw, str) else []
        for u in urls:
            if isinstance(u, str) and u:
                domains.add(_registrable_domain(u))
    return domains


def check_external_corroboration(
    crawl_result: CrawlResult,
    search_fn: Optional[SearchFn],
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    if search_fn is None:
        # The absence of off-page evidence is itself reportable. A report whose
        # whole subject is AI citation should not let "we never looked off-site"
        # sit only in coverage.checks_skipped, where a reader scanning findings
        # will conclude the site is fine. Field research bears this out: two of
        # the strongest "why was this never cited?" cases in
        # research/findings.md are invisible to every on-page check.
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Off-page corroboration was not assessed by this audit",
            severity="info",
            evidence=(
                "This audit reads only the site's own pages, so nothing was "
                "checked off this domain. Every other finding in this report "
                "describes on-page technical health. Whether independent sources "
                "repeat this brand's identity - which is what an assistant weighs "
                "when deciding to cite it - is unknown here, not confirmed "
                "healthy. Field research found this is where the answer often "
                "lives: see research/findings.md."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Search the brand name on a normal search engine and check "
                    "whether any independent domain describes the brand, and "
                    "whether the profiles declared in sameAs actually surface."
                ),
                priority="low",
                details=(
                    "This is a one-minute manual check and it is deliberately "
                    "not automated: the marketplace ships no SERP dependency, so "
                    "the audit stays deterministic and needs no API key or "
                    "external service. An integrator embedding this skill in a "
                    "host agent that already has a search tool can pass a "
                    "search_fn to run_checks()/audit() and get the check's real "
                    "findings instead - see references/external-corroboration.md."
                ),
                effort="quick-win",
            ),
            category="discoverability",
            source_skill="freshness-corroboration",
        ))
        return findings, counter + 1

    brand = _brand_name(crawl_result)
    if not brand:
        # entity_identity already raises "no declared identity" for this case;
        # querying a brand name we could not even extract would be noise.
        return findings, counter

    own_domain = _registrable_domain(crawl_result.seed)
    queried_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    query = f'"{brand}"'

    try:
        hits = list(search_fn(query) or [])
    except Exception:
        # A broken or unreachable provider degrades to "no evidence gathered",
        # never a crashed audit - the caller opted into best-effort, not a
        # hard dependency.
        return findings, counter

    if not hits:
        # Zero results is indistinguishable from a rate-limited, blocked or
        # misconfigured provider - the shipped adapters all degrade to [] on
        # failure. Absence of evidence is not evidence of absence, so this
        # must not become a "nothing corroborates this brand" finding.
        return findings, counter

    independent_domains = sorted({
        _registrable_domain(hit["url"])
        for hit in hits
        if hit.get("url") and _registrable_domain(hit["url"]) != own_domain
    })

    if not independent_domains:
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="No independent third-party source corroborates the brand name",
            severity="high",
            evidence=(
                f"Query {query} against the configured search provider returned "
                f"{len(hits)} result(s) as of {queried_at}, all of them on "
                f"{own_domain} and none on any other domain. An assistant weighing whether "
                f"independent sources repeat this brand's claims has nothing "
                f"to weigh it against."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Get the brand listed on at least one independent, "
                    "authoritative third party - an industry directory, a "
                    "marketplace listing, a press mention, or (if genuinely "
                    "notable) Wikipedia/Wikidata - and link to it via sameAs."
                ),
                priority="high",
                details=(
                    "This result is point-in-time and provider-dependent - "
                    "re-run periodically rather than treating a single query "
                    "as conclusive."
                ),
            ),
            category="discoverability",
            source_skill="freshness-corroboration",
        ))
        counter += 1
        return findings, counter

    declared = _same_as_domains(crawl_result)
    if declared and not (declared & set(independent_domains)):
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Declared sameAs profiles are not among the sources that actually surface for the brand",
            severity="medium",
            evidence=(
                f"Organization JSON-LD declares sameAs to {sorted(declared)}, "
                f"but query {query} as of {queried_at} surfaced independent "
                f"results only on {independent_domains}, none overlapping. "
                f"The declared identity sources may be stale, unindexed, or "
                f"unauthoritative for this brand."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Verify each sameAs URL still resolves and is actually "
                    "indexed for this brand; replace or supplement any that "
                    "are not with sources that do surface."
                ),
                priority="medium",
                details=(
                    "This result is point-in-time and provider-dependent - "
                    "re-run periodically rather than treating a single query "
                    "as conclusive."
                ),
            ),
            category="discoverability",
            source_skill="freshness-corroboration",
        ))
        counter += 1

    return findings, counter
