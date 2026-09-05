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


def _jsonld_modification_dates(crawl_result: CrawlResult) -> list[datetime]:
    stamps: list[datetime] = []
    for page in crawl_result.pages.values():
        if page.soup is None:
            continue
        sd = extract_structured_data(page.soup)
        for block in sd.valid_blocks:
            for stamp in _walk_for_dates(block.data):
                dt = _parse_iso(stamp)
                if dt is not None:
                    stamps.append(dt)
    return stamps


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

    jsonld_dates = _jsonld_modification_dates(crawl_result)
    newest_jsonld = max(jsonld_dates, default=None)
    newest_sitemap = sitemap.newest()

    candidates = [d for d in (newest_jsonld, newest_sitemap) if d is not None]
    newest = max(candidates, default=None)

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
        source = "sitemap" if newest == newest_sitemap else "JSON-LD"
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Newest modification signal on the site is over a year old",
            severity="medium",
            evidence=(
                f"The freshest signal found across sitemap and JSON-LD is "
                f"{newest.isoformat()} ({source}), {age_days:.0f} days ago. "
                f"Assistants and crawlers treat sites with no recent updates "
                f"as abandoned even when they are not."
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
        ))
        counter += 1

    return findings, counter
