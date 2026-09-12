"""Orientation detector: does a visitor arriving mid-journey know where they
are and what this page is?

An AI assistant deep-links a user straight into a product page or a support
article. If that page has no clear title, no unique H1, and no breadcrumb
trail, the visitor's first moment on the site is disorientation - and the
common response to disorientation is to leave.

Three failure modes:

* **Pages missing an H1** - the page has no single top-level heading a
  reader can anchor on. Medium.
* **Pages with duplicate titles across templates** - the same <title>
  string appears on structurally different pages, so a browser tab, search
  result, or assistant citation cannot distinguish them. Medium.
* **No breadcrumbs anywhere** - neither BreadcrumbList JSON-LD nor a
  visible breadcrumb component. Users cannot see how deep in the site they
  landed. Low.
"""
from __future__ import annotations

from common.link_crawler import CrawlResult
from common.schema import Finding, Report, SuggestedAction
from common.structured_data import extract as extract_structured_data

__all__ = ["check_orientation"]

_MIN_TEMPLATE_SAMPLE = 2


def check_orientation(
    crawl_result: CrawlResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    if not crawl_result.pages:
        return findings, counter

    # -- Missing H1 ------------------------------------------------------------
    missing_h1 = sorted(
        p.url for p in crawl_result.pages.values()
        if not p.heading_texts(level=1)
    )
    if missing_h1 and len(missing_h1) / len(crawl_result.pages) >= 0.5:
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Most fetched pages have no H1 heading",
            severity="medium",
            evidence=(
                f"{len(missing_h1)}/{len(crawl_result.pages)} fetched pages "
                f"carry no <h1>. A visitor deep-linked to one of these pages "
                f"has no top-level anchor telling them what the page is about."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Emit exactly one <h1> per page, stating what the page is "
                    "about in the reader's language."
                ),
                priority="medium",
                effort="template-change",
            ),
            category="engagement",
            source_skill="engagement-audit",
            affected_urls=tuple(missing_h1[:10]),
        ))
        counter += 1

    # -- Duplicate titles ------------------------------------------------------
    titles: dict[str, list[str]] = {}
    for page in crawl_result.pages.values():
        if page.title:
            # Deduplicate on the page's own URL. ``crawl_result.pages`` is keyed
            # by normalised URL while ``page.url`` is the post-redirect URL, so
            # two keys (``https://x.com`` and ``https://x.com/``) can collapse to
            # one real page - which previously reported "reused across 2 pages"
            # listing the *same* URL twice. A page is not a duplicate of itself.
            urls = titles.setdefault(page.title, [])
            if page.url not in urls:
                urls.append(page.url)
    duplicate_groups = {t: urls for t, urls in titles.items() if len(urls) > 1}
    if duplicate_groups:
        offending_urls = sorted(u for urls in duplicate_groups.values() for u in urls)
        first_title = next(iter(duplicate_groups))
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Different pages share the same <title>",
            severity="medium",
            evidence=(
                f"{len(duplicate_groups)} title string(s) are reused across "
                f"{len(offending_urls)} pages. Example: title "
                f"{first_title!r} appears on "
                f"{', '.join(duplicate_groups[first_title][:3])}."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Give every page a unique <title> that reflects its specific "
                    "content. Include the section or product name, not just the brand."
                ),
                priority="medium",
                details=(
                    "Template pattern: <title>{page-specific name} | {brand}</title>. "
                    "The page-specific part should be the H1 or a close paraphrase, "
                    "not a generic template default like 'Home' or 'Page'."
                ),
                effort="template-change",
            ),
            category="engagement",
            source_skill="engagement-audit",
            affected_urls=tuple(offending_urls[:10]),
        ))
        counter += 1

    # -- No breadcrumbs --------------------------------------------------------
    has_breadcrumb = False
    for page in crawl_result.pages.values():
        if page.soup is None:
            continue
        sd = extract_structured_data(page.soup)
        if sd.has_type("BreadcrumbList"):
            has_breadcrumb = True
            break
    if not has_breadcrumb:
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="No breadcrumbs (BreadcrumbList JSON-LD) anywhere on the site",
            severity="low",
            evidence=(
                f"0/{len(crawl_result.pages)} fetched pages declare a "
                f"BreadcrumbList JSON-LD block (checked via <script "
                f"type=\"application/ld+json\"> parsing on every fetched "
                f"page). This covers only the machine-readable signal search "
                f"engines and assistants parse directly; see the separate "
                f"'No visible breadcrumb trail' finding (visible_wayfinding "
                f"check) for whether a human-visible breadcrumb UI exists "
                f"independent of this markup."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Add BreadcrumbList JSON-LD (and a visible breadcrumb "
                    "component) on category, product, and article pages."
                ),
                priority="low",
                details=(
                    "Example on a product page:\n"
                    "  { \"@context\": \"https://schema.org\",\n"
                    "    \"@type\": \"BreadcrumbList\",\n"
                    "    \"itemListElement\": [\n"
                    "      {\"@type\": \"ListItem\", \"position\": 1, "
                    "\"name\": \"Home\", \"item\": \"https://<host>/\"},\n"
                    "      {\"@type\": \"ListItem\", \"position\": 2, "
                    "\"name\": \"Shoes\", \"item\": \"https://<host>/c/shoes/\"},\n"
                    "      {\"@type\": \"ListItem\", \"position\": 3, "
                    "\"name\": \"<Product name>\"}\n"
                    "    ]}"
                ),
                effort="template-change",
            ),
            category="engagement",
            source_skill="engagement-audit",
            affected_urls=tuple(sorted(crawl_result.pages)[:5]),
        ))
        counter += 1

    return findings, counter
