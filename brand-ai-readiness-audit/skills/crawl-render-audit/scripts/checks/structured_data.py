"""Structured-data detector: is the site machine-readable to an assistant?

Three failure modes:

* **No structured data anywhere** - the crawl surfaced no JSON-LD, no
  microdata, no OpenGraph. An assistant reading these pages has to infer
  everything from prose, which it will do inconsistently. High.
* **JSON-LD present but broken** - a consumer discards these blocks
  wholesale, so the site is instrumented in appearance only. Worse than
  nothing, because the operator believes the markup is doing work it is not.
  High.
* **No Organization/LocalBusiness entity** - the site nowhere declares who
  it is. Assistants have to guess entity identity from the domain and the
  visible text, and that is exactly where the entity-ambiguity findings in
  the freshness skill come from. Medium.
"""
from __future__ import annotations

from common.link_crawler import CrawlResult
from common.outcomes import FAIL, INSUFFICIENT_EVIDENCE, PASS, CheckOutcome
from common.schema import Finding, Report, SuggestedAction
from common.structured_data import extract as extract_structured_data

__all__ = ["check_structured_data"]

_CHECK = "structured_data"

_ENTITY_TYPES = ("Organization", "LocalBusiness", "Corporation", "Store", "OnlineStore", "Restaurant")


def check_structured_data(
    crawl_result: CrawlResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int, list[CheckOutcome]]:
    findings: list[Finding] = []
    outcomes: list[CheckOutcome] = []
    counter = counter_start

    if not crawl_result.pages:
        for condition in ("no_structured_data", "invalid_jsonld", "no_entity"):
            outcomes.append(CheckOutcome(
                check=_CHECK, condition=condition, status=INSUFFICIENT_EVIDENCE,
                detail="no pages fetched; cannot assess structured data.",
                scope="site", source_skill="crawl-render-audit",
            ))
        return findings, counter, outcomes

    by_page = {url: extract_structured_data(page.soup) for url, page in crawl_result.pages.items()}

    # -- Site-wide absence -----------------------------------------------------
    if all(sd.is_empty for sd in by_page.values()):
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Site declares no machine-readable structured data",
            severity="high",
            evidence=(
                f"None of the {len(by_page)} sampled pages carry JSON-LD, "
                f"microdata, or OpenGraph tags. Assistants have to infer every "
                f"fact from prose, which they do inconsistently across sessions."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Add schema.org JSON-LD to key page types. Start with "
                    "Organization on the homepage and Product/Article on "
                    "content pages."
                ),
                priority="high",
                details=(
                    "Minimal homepage block:\n"
                    "  <script type=\"application/ld+json\">\n"
                    "  { \"@context\": \"https://schema.org\",\n"
                    "    \"@type\": \"Organization\",\n"
                    "    \"name\": \"<Brand>\",\n"
                    "    \"url\": \"https://<host>/\",\n"
                    "    \"logo\": \"https://<host>/logo.png\",\n"
                    "    \"sameAs\": [ \"https://www.linkedin.com/company/...\",\n"
                    "                 \"https://twitter.com/...\" ] }\n"
                    "  </script>\n"
                    "Then add Product / Article / FAQPage blocks on the "
                    "matching templates. Validate at validator.schema.org before shipping."
                ),
                effort="template-change",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=tuple(sorted(by_page)[:5]),
        ))
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="no_structured_data", status=FAIL,
            detail=findings[-1].evidence, scope="site",
            finding_id=findings[-1].id, source_skill="crawl-render-audit",
        ))
        counter += 1
        # Deliberately no early return: invalid_jsonld and no_entity are
        # still independently, honestly evaluable even when there is zero
        # structured data at all (0 blocks trivially means 0 invalid blocks,
        # and "no entity" is genuinely true here too) - see common/outcomes.py
        # and the confidence-notes rationale for why accuracy of the
        # tri-state wins over avoiding a second, non-redundant finding.
    else:
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="no_structured_data", status=PASS,
            detail=f"{sum(1 for sd in by_page.values() if not sd.is_empty)}/{len(by_page)} sampled pages carry some structured data.",
            scope="site", source_skill="crawl-render-audit",
        ))

    # -- Broken JSON-LD --------------------------------------------------------
    broken_pages = sorted(
        url for url, sd in by_page.items() if sd.invalid_blocks
    )
    if broken_pages:
        first = by_page[broken_pages[0]].invalid_blocks[0]
        error_snippet = (first.error or "").strip()[:120]
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Pages ship invalid JSON-LD that consumers will discard",
            severity="high",
            evidence=(
                f"{len(broken_pages)}/{len(by_page)} fetched pages contain a "
                f"<script type=\"application/ld+json\"> block that fails to "
                f"parse. Example error: {error_snippet!r}. Broken markup is "
                f"worse than absent - the page looks instrumented and is not."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Validate JSON-LD before shipping. A missing comma or an "
                    "unescaped quote invalidates the whole block."
                ),
                priority="high",
                details=(
                    "Add validator.schema.org to your deployment checklist, or "
                    "wire a JSON parse in CI over every rendered template's "
                    "ld+json block. Most breakage in the wild is unescaped "
                    "quotes in prose fields (name, description) or trailing "
                    "commas leaking in from a template partial."
                ),
                effort="quick-win",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=tuple(broken_pages[:10]),
        ))
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="invalid_jsonld", status=FAIL,
            detail=findings[-1].evidence, scope="site",
            finding_id=findings[-1].id, source_skill="crawl-render-audit",
        ))
        counter += 1
    else:
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="invalid_jsonld", status=PASS,
            detail=f"0/{len(by_page)} sampled pages carry unparseable JSON-LD.",
            scope="site", source_skill="crawl-render-audit",
        ))

    # -- No entity anywhere ----------------------------------------------------
    has_entity = any(sd.has_type(*_ENTITY_TYPES) for sd in by_page.values())
    if not has_entity:
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="No Organization or LocalBusiness entity declared anywhere",
            severity="medium",
            evidence=(
                f"None of the {len(by_page)} sampled pages carry a JSON-LD "
                f"Organization, LocalBusiness, or comparable entity type. "
                f"Checked: {', '.join(sorted(by_page)[:3])}"
                f"{', ...' if len(by_page) > 3 else ''}. Assistants must guess "
                f"identity from domain and prose."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Add an Organization or LocalBusiness JSON-LD block to the "
                    "homepage with name, url, logo, and sameAs pointing at "
                    "official social profiles."
                ),
                priority="medium",
                details=(
                    "For a physical business use LocalBusiness with address, "
                    "geo, openingHoursSpecification, telephone. For a purely "
                    "online brand use Organization with founder, foundingDate, "
                    "sameAs pointing at LinkedIn, Wikipedia if any, Crunchbase, "
                    "official Twitter/X and Facebook profiles."
                ),
                effort="quick-win",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=tuple(sorted(by_page)[:5]),
        ))
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="no_entity", status=FAIL,
            detail=findings[-1].evidence, scope="site",
            finding_id=findings[-1].id, source_skill="crawl-render-audit",
        ))
        counter += 1
    else:
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="no_entity", status=PASS,
            detail=f"at least one of {len(by_page)} sampled pages declares an Organization/LocalBusiness/... entity type.",
            scope="site", source_skill="crawl-render-audit",
        ))

    return findings, counter, outcomes
