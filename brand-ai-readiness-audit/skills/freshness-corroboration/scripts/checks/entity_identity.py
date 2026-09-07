"""Entity-identity detector: is it unambiguous which real-world thing this
site represents?

The failure this catches is entity conflation: a bakery named after a common
word, a startup sharing its name with a public company, a store whose brand
sits inside a nearly-identical brand's search results. Assistants merge
facts across those, and the answer they produce quotes one entity's price
next to another entity's contact details.

Two failure modes derivable from the site's own markup:

* **No Organization entity declared anywhere** - the site never states, in
  machine-readable form, "this is who we are." Every entity-ambiguity
  incident downstream starts here. High.
* **Entity declared but no sameAs** - Organization JSON-LD exists but has
  no ``sameAs`` links pointing at authoritative external profiles
  (Wikipedia, Wikidata, official social accounts, LinkedIn, Crunchbase).
  Assistants cannot cross-check identity against another source. Medium.

Superseded-claims corroboration (Tier B/C in the research notes) requires
querying external assistants, so it is deferred to human research and
recorded as skipped in the audit's coverage block.
"""
from __future__ import annotations

from typing import Any

from common.link_crawler import CrawlResult
from common.schema import Finding, Report, SuggestedAction
from common.structured_data import extract as extract_structured_data

__all__ = ["check_entity_identity"]

_ENTITY_TYPES = ("Organization", "LocalBusiness", "Corporation", "Store",
                 "OnlineStore", "Restaurant")


def _same_as_urls(node: Any) -> list[str]:
    """Every sameAs URL declared on this JSON-LD node."""
    if not isinstance(node, dict):
        return []
    raw = node.get("sameAs")
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, str)]
    return []


def check_entity_identity(
    crawl_result: CrawlResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    entities: list[dict] = []
    entity_urls: list[str] = []
    broken_jsonld_urls: list[str] = []
    for url, page in crawl_result.pages.items():
        if page.soup is None:
            continue
        sd = extract_structured_data(page.soup)
        if sd.invalid_blocks:
            broken_jsonld_urls.append(url)
        for entity_type in _ENTITY_TYPES:
            found = sd.nodes_of_type(entity_type)
            entities.extend(found)
            entity_urls.extend([url] * len(found))

    # -- No entity anywhere ----------------------------------------------------
    if not entities:
        broken_note = ""
        if broken_jsonld_urls:
            broken_sample = ", ".join(sorted(broken_jsonld_urls)[:3])
            broken_note = (
                f" {len(broken_jsonld_urls)}/{len(crawl_result.pages)} of these "
                f"pages carry a JSON-LD block that fails to parse ({broken_sample}) "
                f"- see the crawl-render-audit finding 'Pages ship invalid "
                f"JSON-LD that consumers will discard' for the same pages. An "
                f"Organization/LocalBusiness entity may be declared there but "
                f"discarded by every consumer because the block is malformed, "
                f"not because identity was never attempted."
            )
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Site does not machine-readably declare its own identity",
            severity="high",
            evidence=(
                f"None of the {len(crawl_result.pages)} fetched pages carry an "
                f"Organization, LocalBusiness, Corporation, or comparable entity "
                f"JSON-LD block.{broken_note} Every assistant answer about "
                f"'what is this brand' is stitched together from prose."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Add an Organization or LocalBusiness JSON-LD block to the "
                    "homepage, with name, url, logo, and sameAs pointing at "
                    "authoritative external profiles."
                ),
                priority="high",
                details=(
                    "Minimal Organization block:\n"
                    "  <script type=\"application/ld+json\">\n"
                    "  { \"@context\": \"https://schema.org\",\n"
                    "    \"@type\": \"Organization\",\n"
                    "    \"@id\": \"https://<host>/#org\",\n"
                    "    \"name\": \"<Brand>\",\n"
                    "    \"url\": \"https://<host>/\",\n"
                    "    \"logo\": \"https://<host>/logo.png\",\n"
                    "    \"sameAs\": [\n"
                    "      \"https://en.wikipedia.org/wiki/<Brand>\",  // if any\n"
                    "      \"https://www.linkedin.com/company/<slug>\",\n"
                    "      \"https://twitter.com/<handle>\"\n"
                    "    ] }\n"
                    "  </script>"
                ),
                effort="quick-win",
            ),
            category="discoverability",
            source_skill="freshness-corroboration",
            affected_urls=tuple(sorted(crawl_result.pages)[:5]),
        ))
        counter += 1
        return findings, counter

    # -- Entity present but no sameAs ------------------------------------------
    with_sameas = [e for e in entities if _same_as_urls(e)]
    if not with_sameas:
        pages_with_entities = sorted(set(entity_urls))
        sameas_sample = ", ".join(pages_with_entities[:3])
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Entity declared but no sameAs links to external identity sources",
            severity="medium",
            evidence=(
                f"{len(entities)} entity JSON-LD node(s) found across "
                f"{len(pages_with_entities)} page(s) ({sameas_sample}) but none "
                f"declare a sameAs pointing to Wikipedia, Wikidata, LinkedIn, "
                f"Crunchbase, or an official social profile. Assistants have no "
                f"independent corroboration for the site's identity claim, "
                f"which is what makes name collisions cross over."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Add a sameAs array to the Organization JSON-LD listing every "
                    "authoritative external profile the brand controls."
                ),
                priority="medium",
                details=(
                    "sameAs is an array of URLs, each pointing at an "
                    "independent authoritative representation of the same "
                    "entity - Wikipedia, Wikidata, LinkedIn company page, "
                    "Crunchbase, official social profiles, Google Business Profile. "
                    "Each entry lets an assistant cross-check identity against a "
                    "source it already trusts."
                ),
                effort="quick-win",
            ),
            category="discoverability",
            source_skill="freshness-corroboration",
            affected_urls=tuple(pages_with_entities[:10]),
        ))
        counter += 1

    return findings, counter
