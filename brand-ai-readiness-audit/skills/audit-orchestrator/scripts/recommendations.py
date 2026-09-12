"""Proactive-recommendation generator.

Per severity-rubric.md the binary test is: "Is there an observation on this
site that is wrong, missing, or broken?" - if yes it belongs in findings, if
no it belongs here. So every recommendation in this module has a **precondition
that the corresponding defect is not present**. A "you should add sameAs"
recommendation must not fire on a site whose entity-identity finding already
said sameAs is missing; that would be padding.

Recommendations are contextual improvements a healthy site could make to
strengthen how it is found, cited, and experienced. They are not fallbacks for
checks that could not run.
"""
from __future__ import annotations

from common.link_crawler import CrawlResult
from common.schema import Finding, Recommendation, Report, SuggestedAction
from common.sitemap import SitemapResult
from common.structured_data import extract as extract_structured_data


#: Severities that count as "there is a real defect here" when gating a
#: recommendation. `low` and `info` deliberately do not.
_GATING_SEVERITIES = frozenset({"critical", "high", "medium"})


def _has_finding_starting(findings: list[Finding], *prefixes: str) -> bool:
    """Whether any *material* finding title starts with one of the prefixes.

    Used to gate a recommendation on the absence of the related defect. Prefix
    matching is intentional: finding titles carry template names or counts, so
    equality would miss all real cases.

    Findings at `low` or `info` are ignored. Without that, a render gap on
    ``/cart`` - which `common.citation_relevance` has already de-emphasised to
    `low` precisely because no assistant will ever cite a shopping cart -
    suppressed the site-wide `/llms.txt` and `hreflang` recommendations.
    Observed on khoj.city: 11 findings and **zero** recommendations, because two
    of the eleven were `low`-severity gaps on ``/cart`` and ``/search``. A
    post-decision template must not veto advice about the whole site.
    """
    for finding in findings:
        if finding.severity not in _GATING_SEVERITIES:
            continue
        for prefix in prefixes:
            if finding.title.startswith(prefix):
                return True
    return False


def _structured_data_by_page(crawl_result: CrawlResult):
    for page in crawl_result.pages.values():
        if page.soup is None:
            continue
        yield extract_structured_data(page.soup)


def generate(
    crawl_result: CrawlResult,
    sitemap: SitemapResult,
    findings: list[Finding],
) -> list[Recommendation]:
    """Return zero or more proactive recommendations."""
    recs: list[Recommendation] = []
    counter = 1

    if not crawl_result.pages:
        return recs        # nothing to recommend against on a failed audit

    by_page = list(_structured_data_by_page(crawl_result))
    all_types = {t for sd in by_page for t in sd.types}
    has_product = "Product" in all_types
    has_faq = "FAQPage" in all_types
    has_org = any(sd.has_type("Organization", "LocalBusiness", "Corporation",
                              "Store", "OnlineStore", "Restaurant") for sd in by_page)

    entity_defect = _has_finding_starting(findings, "Site does not machine-readably declare",
                                          "No Organization or LocalBusiness")
    structured_defect = _has_finding_starting(findings, "Site declares no machine-readable",
                                              "Pages ship invalid JSON-LD")
    # Only a *site-wide* shell should veto site-wide advice. A render gap on one
    # template is a real defect and is reported as such, but it does not make
    # "publish an llms.txt" or "declare hreflang" bad advice for the rest of the
    # site. Conflating the two left khoj.city with 11 findings and zero
    # recommendations - a report that diagnoses without advising.
    render_defect = _has_finding_starting(findings, "Site-wide render gap")

    # -- 1) AggregateRating on Product markup ---------------------------------
    if has_product and "AggregateRating" not in all_types and "Review" not in all_types:
        recs.append(Recommendation(
            id=Report.recommendation_id(counter),
            title="Add AggregateRating to Product JSON-LD",
            rationale=(
                "Product markup is present and valid, so the discoverability "
                "foundation is in place. Assistants often cite social proof "
                "(ratings, review counts) when comparing options; declaring "
                "AggregateRating gives them a structured hook to quote rather "
                "than paraphrase, and turns 'well-reviewed' claims into "
                "checkable numbers."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Embed AggregateRating (with ratingValue, reviewCount, "
                    "bestRating) inside each Product JSON-LD block."
                ),
                priority="medium",
                effort="quick-win",
            ),
            category="discoverability",
            source_skill="audit-orchestrator",
        ))
        counter += 1

    # -- 2) ContactPoint on Organization --------------------------------------
    if has_org and not entity_defect:
        has_contact_point = False
        for sd in by_page:
            for entity_type in ("Organization", "LocalBusiness", "Corporation"):
                for node in sd.nodes_of_type(entity_type):
                    if node.get("contactPoint") or node.get("telephone"):
                        has_contact_point = True
                        break
                if has_contact_point:
                    break
            if has_contact_point:
                break
        if not has_contact_point:
            recs.append(Recommendation(
                id=Report.recommendation_id(counter),
                title="Add ContactPoint to Organization JSON-LD",
                rationale=(
                    "Organization entity is declared and structurally sound. "
                    "\"How do I contact X\" is a common assistant query pattern; "
                    "a ContactPoint node with contactType and either telephone "
                    "or email is what makes that answer directly extractable "
                    "rather than requiring the assistant to scan a Contact page."
                ),
                suggested_action=SuggestedAction(
                    summary=(
                        "Add contactPoint (with contactType, telephone or email, "
                        "and areaServed if applicable) to the Organization block."
                    ),
                    priority="medium",
                    effort="quick-win",
                ),
                category="discoverability",
                source_skill="audit-orchestrator",
            ))
            counter += 1

    # -- 3) FAQ JSON-LD ---------------------------------------------------------
    if not structured_defect and not has_faq and any(sd.jsonld for sd in by_page):
        recs.append(Recommendation(
            id=Report.recommendation_id(counter),
            title="Add FAQPage JSON-LD to knowledge and support pages",
            rationale=(
                "The site already ships JSON-LD elsewhere, so the operational "
                "capability exists. Assistants preferentially cite FAQPage "
                "markup for question-shaped queries because the Q/A structure "
                "maps 1:1 to what they need to quote. Even one FAQPage block on "
                "the top help topics measurably increases citation surface area."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Add FAQPage JSON-LD to the help, support, and top-of-"
                    "funnel explainer pages, mirroring the visible Q/A copy."
                ),
                priority="low",
                effort="template-change",
            ),
            category="discoverability",
            source_skill="audit-orchestrator",
        ))
        counter += 1

    # -- 4) llms.txt ----------------------------------------------------------
    if not render_defect and sitemap.found:
        recs.append(Recommendation(
            id=Report.recommendation_id(counter),
            title="Publish an /llms.txt to advertise authoritative content to AI crawlers",
            rationale=(
                "Discoverability is healthy (no render-gap findings, sitemap "
                "present), which is the prerequisite for the emerging llms.txt "
                "convention to add value. llms.txt is a plain-Markdown file at "
                "the site root listing canonical URLs and short descriptions "
                "of the most citation-worthy pages; it is analogous to "
                "robots.txt for AI clients that support it, and it costs "
                "almost nothing to publish."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Author /llms.txt at the site root listing the top 10-30 "
                    "canonical URLs with a one-line description each. See "
                    "llmstxt.org for the format."
                ),
                priority="low",
                effort="quick-win",
            ),
            category="discoverability",
            source_skill="audit-orchestrator",
        ))
        counter += 1

    # -- 5) hreflang alternates -----------------------------------------------
    langs = {p.lang.split("-")[0].lower() for p in crawl_result.pages.values() if p.lang}
    if langs == {"en"} and has_org and not render_defect:
        recs.append(Recommendation(
            id=Report.recommendation_id(counter),
            title="Declare hreflang alternates if a non-English audience exists",
            rationale=(
                "Every sampled page declares English (lang=en) and the site is "
                "otherwise healthy. Assistants weighted by the user's inferred "
                "geography will happily cite a regional store's page over the "
                "brand's own if no hreflang tells them which URL is authoritative "
                "for that region. Only relevant if the brand serves non-English "
                "markets - if not, this can be ignored."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Emit <link rel=\"alternate\" hreflang=\"x\"> for every "
                    "locale variant of each page, plus an x-default. Skip "
                    "entirely if the site only serves English speakers."
                ),
                priority="low",
                effort="template-change",
            ),
            category="discoverability",
            source_skill="audit-orchestrator",
        ))
        counter += 1

    return recs
