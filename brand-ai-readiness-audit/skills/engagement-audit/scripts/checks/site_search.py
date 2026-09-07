"""Site-search detectors: can a visitor look for something else once the
page an assistant linked them to isn't what they wanted, and does that
search survive a page load?

Two checks, sharing one widget-detection helper:

* **`no_site_search`** - the check ``references/severity-rubric.md``
  already assumes exists (its own worked example: "No site search on a
  400-page catalogue"). At small scale, missing search is not a real gap -
  a five-page brochure site doesn't need one - so this only fires once the
  known inventory clears a size threshold.
* **`search_state_persistence`** - a distinct failure from the above: the
  site *has* a search entry point, but its state isn't carried anywhere
  durable (no GET query string, no navigable URL at all), so a visitor who
  searches, clicks a result, and returns finds the search gone.

Detection reads whatever DOM `crawl_result.pages[url].soup` already holds -
raw HTML by default, the Playwright-rendered DOM after a `--render` pass.
"""
from __future__ import annotations

from common.link_crawler import CrawlResult
from common.parse_html import ParsedPage
from common.schema import Finding, Report, SuggestedAction
from common.sitemap import SitemapResult

__all__ = ["check_no_site_search", "check_search_state_persistence"]

#: Below this known-URL count, absence of site search is not itself a
#: defect - most small sites navigate fine without one.
_SCALE_THRESHOLD = 50


def _looks_like_search_input(inp) -> bool:
    if (inp.get("type") or "").lower() == "search":
        return True
    for attr in ("placeholder", "aria-label", "name", "id"):
        if "search" in (inp.get(attr) or "").lower():
            return True
    return False


def _looks_like_search_form(form) -> bool:
    if (form.get("role") or "").lower() == "search":
        return True
    blob = " ".join([form.get("id") or "", " ".join(form.get("class") or [])]).lower()
    if "search" in blob:
        return True
    return any(_looks_like_search_input(inp) for inp in form.find_all("input"))


def _search_forms(page: ParsedPage) -> list:
    if page.soup is None:
        return []
    return [form for form in page.soup.find_all("form") if _looks_like_search_form(form)]


def _bare_search_inputs(page: ParsedPage) -> list:
    """Search-like <input> elements with no enclosing <form> - a pure JS widget."""
    if page.soup is None:
        return []
    return [
        inp for inp in page.soup.find_all("input")
        if inp.find_parent("form") is None and _looks_like_search_input(inp)
    ]


def _has_site_search(page: ParsedPage) -> bool:
    return bool(_search_forms(page)) or bool(_bare_search_inputs(page))


def _form_is_persistent(form) -> bool:
    """A GET-method form with at least one named input encodes its state in
    the resulting URL - bookmarkable and back-button-safe. Anything else
    (POST, or a form with no named field at all) loses that state on
    navigation."""
    method = (form.get("method") or "get").strip().lower()
    if method == "post":
        return False
    return any((inp.get("name") or "").strip() for inp in form.find_all("input"))


def check_no_site_search(
    crawl_result: CrawlResult,
    sitemap: SitemapResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    if not crawl_result.pages:
        return findings, counter

    inventory_size = max(len(crawl_result.universe), len(sitemap.urls))
    if inventory_size < _SCALE_THRESHOLD:
        return findings, counter

    pages = list(crawl_result.pages.values())
    if any(_has_site_search(p) for p in pages):
        return findings, counter

    findings.append(Finding(
        id=Report.finding_id(counter),
        title="No site-search entry point found anywhere in the crawl",
        severity="medium",
        evidence=(
            f"Known inventory lists {inventory_size} URLs; 0/{len(pages)} "
            f"sampled pages contain a search input, a form[role=search], or "
            f"a placeholder/label/name matching 'search'. No site-search "
            f"entry point was found anywhere in the crawl. Visitors landing "
            f"mid-catalogue from an assistant link have no way to look for "
            f"something else once the linked page doesn't match what they "
            f"wanted."
        ),
        suggested_action=SuggestedAction(
            summary=(
                "Add a site-search entry point (a visible search box in the "
                "header, or a dedicated /search page linked from primary "
                "navigation)."
            ),
            priority="medium",
            effort="template-change",
        ),
        category="engagement",
        source_skill="engagement-audit",
    ))
    counter += 1
    return findings, counter


def check_search_state_persistence(
    crawl_result: CrawlResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    if not crawl_result.pages:
        return findings, counter

    pages_with_widget: list[tuple[ParsedPage, bool]] = []
    for page in crawl_result.pages.values():
        forms = _search_forms(page)
        bare_inputs = _bare_search_inputs(page)
        if not forms and not bare_inputs:
            continue
        # A page is persistent if ANY of its search widgets is persistent -
        # e.g. a form-based search that also happens to render a decorative
        # JS-only input elsewhere should not be penalised.
        persistent = any(_form_is_persistent(f) for f in forms)
        pages_with_widget.append((page, persistent))

    if not pages_with_widget:
        return findings, counter    # nothing to check; check B covers absence

    non_persistent = [p for p, persistent in pages_with_widget if not persistent]
    if len(non_persistent) < len(pages_with_widget):
        return findings, counter    # at least one page's search survives navigation

    findings.append(Finding(
        id=Report.finding_id(counter),
        title="Site search does not persist its state across navigation",
        severity="medium",
        evidence=(
            f"Site search widget on {len(pages_with_widget)}/"
            f"{len(pages_with_widget)} sampled pages carrying one has no "
            f"GET-method form with a named query field (search is handled "
            f"by a POST form, a form with no named input, or an inline JS "
            f"widget with no enclosing form). Search state is not encoded "
            f"anywhere a browser back-button, reload, or shared link can "
            f"recover it - a visitor who searches on one page and follows "
            f"a result loses their search when they return."
        ),
        suggested_action=SuggestedAction(
            summary=(
                "Submit search as a GET request with the query in a named "
                "field, so results land on a bookmarkable, shareable URL "
                "(e.g. /search?q=...)."
            ),
            priority="medium",
            details=(
                "This does not require abandoning a JS-driven results UI - "
                "it only requires the query to also be reflected in the URL "
                "(via the History API or a plain GET form) so back, reload, "
                "and shared links restore the same results."
            ),
            effort="template-change",
        ),
        category="engagement",
        source_skill="engagement-audit",
        affected_urls=tuple(sorted(p.url for p in non_persistent))[:10],
    ))
    counter += 1
    return findings, counter
