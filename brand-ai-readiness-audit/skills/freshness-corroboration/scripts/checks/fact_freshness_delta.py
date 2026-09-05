"""Fact-freshness-delta detector: do the three modification signals on the
same page agree with each other?

A page can declare its last modification date in three places: the HTTP
``Last-Modified`` header, a JSON-LD ``dateModified``, and a sitemap ``lastmod``.
These usually agree within a few days. When they disagree by a lot, one of
them is stale - and an assistant trying to answer "when was this updated"
picks whichever signal it trusts, which may be the stale one.

The most common failure pattern is:

* JSON-LD ``dateModified`` frozen at the day the template was authored.
* HTTP ``Last-Modified`` reflecting the actual content edit.
* Sitemap ``lastmod`` reflecting the CDN cache purge.

The result is a page that reads as recently updated to a crawler consulting
one signal and years-stale to a crawler consulting another. An assistant
citing the stale one repeats a superseded claim.

One failure mode:

* **Divergent modification signals** - two of the three signals differ by
  more than ``_STALE_GAP_DAYS`` (default 180) on the same page. Medium.
"""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Optional

from common.link_crawler import CrawlResult
from common.schema import Finding, Report, SuggestedAction
from common.sitemap import SitemapResult
from common.structured_data import extract as extract_structured_data

__all__ = ["check_fact_freshness_delta"]

#: Below this share of pages exhibiting divergence, no finding fires. A
#: single divergent page can be a template that was legitimately updated
#: without touching the sitemap; the pattern only matters when it repeats.
_MAJORITY = 0.5

#: Number of days two modification signals may differ on the same URL before
#: we consider them divergent. 180 chosen because normal cadences (weekly
#: rebuilds, monthly sitemap regenerations) sit well below it and only real
#: neglect crosses the threshold.
_STALE_GAP_DAYS = 180


def _parse_http_date(text: str) -> Optional[datetime]:
    if not text or not text.strip():
        return None
    try:
        dt = parsedate_to_datetime(text.strip())
    except (TypeError, ValueError):
        return None
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _parse_iso(text: Any) -> Optional[datetime]:
    if not isinstance(text, str) or not text.strip():
        return None
    text = text.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        try:
            dt = datetime.fromisoformat(text.split("T")[0])
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _jsonld_datemodified(page) -> Optional[datetime]:
    if page.soup is None:
        return None
    sd = extract_structured_data(page.soup)
    latest: Optional[datetime] = None
    for block in sd.valid_blocks:
        for value in _walk_for_dates(block.data):
            dt = _parse_iso(value)
            if dt is not None and (latest is None or dt > latest):
                latest = dt
    return latest


def _walk_for_dates(node: Any) -> list[str]:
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


def check_fact_freshness_delta(
    crawl_result: CrawlResult,
    sitemap: SitemapResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    if not crawl_result.pages:
        return findings, counter

    sitemap_by_url = {entry.loc: entry.lastmod for entry in sitemap.entries_with_lastmod}

    divergent: list[tuple[str, str]] = []
    total_with_two_signals = 0

    for url, page in crawl_result.pages.items():
        signals: dict[str, datetime] = {}
        http_dt = _parse_http_date(page.last_modified)
        if http_dt is not None:
            signals["HTTP Last-Modified"] = http_dt
        jsonld_dt = _jsonld_datemodified(page)
        if jsonld_dt is not None:
            signals["JSON-LD dateModified"] = jsonld_dt
        sitemap_dt = sitemap_by_url.get(url)
        if sitemap_dt is not None:
            signals["sitemap <lastmod>"] = sitemap_dt

        if len(signals) < 2:
            continue
        total_with_two_signals += 1

        stamps = sorted(signals.items(), key=lambda kv: kv[1])
        oldest_name, oldest = stamps[0]
        newest_name, newest = stamps[-1]
        gap_days = (newest - oldest).total_seconds() / 86400.0
        if gap_days > _STALE_GAP_DAYS:
            divergent.append((
                url,
                f"{oldest_name}={oldest.date().isoformat()} vs "
                f"{newest_name}={newest.date().isoformat()} ({gap_days:.0f} days apart)"
            ))

    if not divergent or total_with_two_signals == 0:
        return findings, counter

    share = len(divergent) / total_with_two_signals
    if share < _MAJORITY:
        return findings, counter

    sample = "; ".join(f"{url} — {reason}" for url, reason in divergent[:3])
    findings.append(Finding(
        id=Report.finding_id(counter),
        title="Modification signals on the same page disagree by months",
        severity="medium",
        evidence=(
            f"{len(divergent)}/{total_with_two_signals} pages carrying two or "
            f"more modification signals show a gap of more than {_STALE_GAP_DAYS} "
            f"days between their oldest and newest signal. An assistant "
            f"consulting the stale signal repeats a superseded 'last updated' "
            f"claim. Samples: {sample}."
        ),
        suggested_action=SuggestedAction(
            summary=(
                "Regenerate JSON-LD dateModified from the same source of truth "
                "as the HTTP Last-Modified header - usually the file's git or CMS "
                "modification time - and republish the sitemap so lastmod agrees."
            ),
            priority="medium",
            details=(
                "Concretely: set JSON-LD dateModified from the template's server-"
                "side render time (or the last CMS edit timestamp for CMS-driven "
                "content), have your CDN pass through the origin's Last-Modified "
                "header rather than replacing it with the cache date, and "
                "regenerate the sitemap after every deploy so <lastmod> matches."
            ),
            effort="template-change",
        ),
        category="discoverability",
        source_skill="freshness-corroboration",
        affected_urls=tuple(url for url, _ in divergent[:10]),
    ))
    return findings, counter + 1
