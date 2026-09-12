"""Modification-signals detector: does the site tell crawlers when content
changed?

An assistant faced with two candidate answers - one from a training snapshot,
one from a freshly fetched page - has to decide which is newer. It leans on
three signals in order of trust: JSON-LD ``dateModified``/``datePublished``,
sitemap ``lastmod``, and the HTTP ``Last-Modified`` header. When none of
those exist, the fetched page loses the trust contest and the assistant
falls back to whatever it remembers.

Two failure modes:

* **No modification signal anywhere** - neither sitemap lastmod nor any
  JSON-LD dateModified across the crawl. High.
* **Newest signal is stale** - the freshest modification date across the
  whole site is more than 365 days ago. Assistants and crawlers alike treat
  the site as abandoned. Medium.
"""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit
from typing import Any

from common.link_crawler import CrawlResult
from common.schema import Finding, Report, SuggestedAction
from common.sitemap import SitemapResult
from common.structured_data import extract as extract_structured_data

__all__ = ["check_modification_signals"]

#: Threshold beyond which a site's newest modification date is treated as stale.
#: One year chosen because seasonal sites (annual events, yearly reports) should
#: not trigger it, but a genuinely abandoned brand always will.
_STALE_DAYS = 365

#: Window within which a page's publication date is *reported* as recent. This
#: is not a calibrated threshold and nothing is scored on it: the field corpus
#: puts the cited/ignored boundary somewhere under 12 days (n=6), which is far
#: too little to set a constant. The finding it produces is `info` and says so.
_RECENT_REPORTING_WINDOW_DAYS = 30


def _parse_iso(text: Any) -> datetime | None:
    if not isinstance(text, str) or not text.strip():
        return None
    text = text.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = datetime.fromisoformat(text.split("T")[0])
        except ValueError:
            return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _jsonld_modification_dates(crawl_result: CrawlResult) -> list[tuple[datetime, str]]:
    """Every dateModified/datePublished value found, paired with the URL of
    the page that declared it, so a stale-signal finding can point at the
    specific page rather than an unattributed date."""
    stamps: list[tuple[datetime, str]] = []
    for url, page in crawl_result.pages.items():
        if page.soup is None:
            continue
        sd = extract_structured_data(page.soup)
        for block in sd.valid_blocks:
            for stamp in _walk_for_dates(block.data):
                dt = _parse_iso(stamp)
                if dt is not None:
                    stamps.append((dt, url))
    return stamps


#: Types whose publication date describes *this page's own content*. A listing
#: page (Blog, CollectionPage, WebPage) usually carries the date of its newest
#: child, so "published 2 days ago" on a blog index means the blog is active,
#: not that the page is too new to be indexed. Validation caught exactly that
#: false positive on blog.hubspot.com.
_ARTICLE_TYPES = {
    "article", "blogposting", "newsarticle", "techarticle", "report",
    "scholarlyarticle", "socialmediaposting", "liveblogposting",
}


def _self_url(node: dict) -> str | None:
    """The URL an article node claims to be about, if it declares one."""
    main = node.get("mainEntityOfPage")
    if isinstance(main, dict):
        main = main.get("@id") or main.get("url")
    for value in (main, node.get("url"), node.get("@id")):
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _same_page(candidate: str, page_url: str) -> bool:
    """Compare a declared URL against the page URL, ignoring scheme, www,
    trailing slash and fragment. Relative values resolve against the page."""
    resolved = urljoin(page_url, candidate)
    def norm(u: str) -> str:
        parts = urlsplit(u)
        return (parts.netloc.lower().removeprefix("www.") + parts.path.rstrip("/")) or u
    return norm(resolved) == norm(page_url)


def _article_dates_for(crawl_result: CrawlResult, target_url: str) -> list[datetime]:
    """Dates from article JSON-LD that is about *this page*, not about pages it
    links to.

    A listing page routinely embeds an ``Article`` node per linked post -
    blog.hubspot.com ships 27 of them, the newest two days old - so a bare
    type check would report the index as "published recently" whenever the blog
    published anything. Validation caught exactly that. A node therefore counts
    only when it identifies itself as being about this URL via
    ``mainEntityOfPage``/``url``/``@id``.

    A node that declares no URL at all is ambiguous, so it counts only when it
    is the page's *only* article node - then there is nothing else it could be
    describing. The bias is deliberately toward a missed finding rather than a
    false one: this is an `info` observation, not a defect.
    """
    page = crawl_result.pages.get(target_url)
    if page is None or page.soup is None:
        return []

    page_url = page.url or target_url
    identified: list[datetime] = []
    unidentified: list[datetime] = []
    article_nodes = 0

    sd = extract_structured_data(page.soup)
    for block in sd.valid_blocks:
        stack: list[Any] = [block.data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
                continue
            if not isinstance(node, dict):
                continue
            stack.extend(v for v in node.values() if isinstance(v, (dict, list)))
            raw_type = node.get("@type")
            types = raw_type if isinstance(raw_type, list) else [raw_type]
            if not any(isinstance(x, str) and x.lower() in _ARTICLE_TYPES for x in types):
                continue
            article_nodes += 1
            dates = [d for d in (_parse_iso(node.get(k))
                                 for k in ("datePublished", "dateModified")) if d]
            if not dates:
                continue
            declared = _self_url(node)
            if declared is None:
                unidentified.extend(dates)
            elif _same_page(declared, page_url):
                identified.extend(dates)

    if identified:
        return identified
    return unidentified if article_nodes == 1 else []


def _walk_for_dates(node: Any) -> list[str]:
    """Return every dateModified / datePublished value at any depth."""
    found: list[str] = []
    if isinstance(node, dict):
        for key in ("dateModified", "datePublished"):
            value = node.get(key)
            if isinstance(value, str):
                found.append(value)
        for value in node.values():
            found.extend(_walk_for_dates(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_walk_for_dates(item))
    return found


def check_modification_signals(
    crawl_result: CrawlResult,
    sitemap: SitemapResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    jsonld_stamps = _jsonld_modification_dates(crawl_result)
    newest_jsonld_pair = max(jsonld_stamps, default=None, key=lambda pair: pair[0])
    newest_sitemap_entry = max(
        sitemap.entries_with_lastmod, default=None, key=lambda e: e.lastmod
    )

    candidates: list[tuple[datetime, str, str]] = []
    if newest_jsonld_pair is not None:
        candidates.append((newest_jsonld_pair[0], "JSON-LD", newest_jsonld_pair[1]))
    if newest_sitemap_entry is not None:
        candidates.append((newest_sitemap_entry.lastmod, "sitemap", newest_sitemap_entry.loc))
    newest_triple = max(candidates, default=None, key=lambda triple: triple[0])
    newest = newest_triple[0] if newest_triple is not None else None

    # -- No signal anywhere ----------------------------------------------------
    if newest is None:
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="No modification signals: nothing declares when content changed",
            severity="high",
            evidence=(
                f"Neither sitemap <lastmod> nor JSON-LD dateModified/datePublished "
                f"appeared across {len(crawl_result.pages)} fetched pages or "
                f"{len(sitemap.entries)} sitemap entries. An assistant cannot "
                f"tell whether a freshly fetched page is newer than what it "
                f"already knows."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Emit dateModified in JSON-LD on articles and product pages; "
                    "populate <lastmod> in the sitemap; ensure the origin returns "
                    "a correct Last-Modified header."
                ),
                priority="high",
                details=(
                    "JSON-LD example inside an Article/Product node:\n"
                    "  \"datePublished\": \"2026-01-15T09:00:00+00:00\",\n"
                    "  \"dateModified\": \"2026-09-01T14:32:00+00:00\"\n"
                    "For the HTTP header, ensure your CDN forwards the origin's "
                    "Last-Modified rather than stamping the cache date."
                ),
                effort="template-change",
            ),
            category="discoverability",
            source_skill="freshness-corroboration",
        ))
        counter += 1
        return findings, counter

    # -- Newest signal is stale ------------------------------------------------
    age_days = (datetime.now(timezone.utc) - newest).total_seconds() / 86400.0
    if age_days > _STALE_DAYS:
        _, source, source_url = newest_triple
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Newest modification signal on the site is over a year old",
            severity="medium",
            evidence=(
                f"The freshest signal found across sitemap and JSON-LD is "
                f"{newest.isoformat()} ({source}: {source_url}), "
                f"{age_days:.0f} days ago. Assistants and crawlers treat sites "
                f"with no recent updates as abandoned even when they are not."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Publish a real update - a dated announcement, a refreshed "
                    "product page - and make sure the modification timestamp "
                    "propagates into the sitemap and JSON-LD."
                ),
                priority="medium",
                effort="quick-win",
            ),
            category="discoverability",
            source_skill="freshness-corroboration",
            affected_urls=(source_url,),
        ))
        counter += 1

    # -- the audited page may simply be too new to be indexed yet -------------
    # Google can rank a page within days of publication; assistant retrieval
    # indexes lag by considerably more. A page can therefore hold a top-5 Google
    # slot and be absent from every assistant index, with nothing wrong with it.
    # Field-measured: the one ignored page in the keyboard query was 2 days old
    # when the queries ran, against cited pages of 12, 131, 135, 176 and 176
    # days - research/findings.md, Finding 7.
    seed_dates = _article_dates_for(crawl_result, crawl_result.seed)
    if seed_dates:
        seed_newest = max(seed_dates)
        seed_age_days = (datetime.now(timezone.utc) - seed_newest).total_seconds() / 86400.0
        if 0 <= seed_age_days <= _RECENT_REPORTING_WINDOW_DAYS:
            findings.append(Finding(
                id=Report.finding_id(counter),
                title="Audited page was published recently and may not be indexed by assistants yet",
                severity="info",
                evidence=(
                    f"{crawl_result.seed} declares article JSON-LD dated "
                    f"{seed_newest.date().isoformat()}, {seed_age_days:.0f} day(s) "
                    f"ago. Search engines index new pages within days; the "
                    f"retrieval indexes assistants cite from lag well behind that. "
                    f"A page this new can rank in conventional search and still be "
                    f"absent from every assistant's index, with no defect on the "
                    f"page itself. The {_RECENT_REPORTING_WINDOW_DAYS}-day window "
                    f"here is a reporting convention, not a calibrated threshold - "
                    f"the field corpus is too small (n=6) to place a real boundary."
                ),
                suggested_action=SuggestedAction(
                    summary=(
                        "Nothing to fix on this page for recency alone. Re-audit, "
                        "and re-check assistant citations, a few weeks after "
                        "publication before concluding the page has a problem."
                    ),
                    priority="low",
                    details=(
                        "Absence of citations for a page this new is expected and "
                        "is not evidence of a technical fault. Treat the other "
                        "findings in this report on their own merits; do not read "
                        "a clean report on a brand-new page as proof that it will "
                        "be cited once indexed."
                    ),
                    effort="quick-win",
                ),
                category="discoverability",
                source_skill="freshness-corroboration",
                affected_urls=(crawl_result.seed,),
            ))
            counter += 1

    return findings, counter
