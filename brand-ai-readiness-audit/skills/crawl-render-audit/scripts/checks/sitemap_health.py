"""Sitemap-health detector: does the site publish a machine-readable inventory,
and does that inventory carry the freshness signals crawlers rely on?

A sitemap is the cheapest thing in the audit surface: one document declares
the shape of the site and, in almost all cases, when each URL last changed.
Its absence forces every downstream consumer to guess.

Three failure modes:

* **No sitemap found** - neither robots.txt nor the conventional locations
  produced one. High: every crawler falls back to link-graph discovery, which
  misses orphaned pages and undercounts modification cadence.
* **Sparse lastmod coverage** - the sitemap exists but most entries omit
  ``lastmod``. Medium: crawlers cannot prioritise what changed.
* **Sitemap present but malformed** - parse errors surfaced during fetch.
  Medium: partial data reaches consumers, which is worse than a clean 404.
"""
from __future__ import annotations

from common.schema import Finding, Report, SuggestedAction
from common.sitemap import SitemapResult

__all__ = ["check_sitemap_health"]

#: Below this share of entries with a lastmod, freshness signals are too sparse
#: to be usable. 0.5 chosen so a site with a mix of tracked-and-untracked URLs
#: does not trigger the finding; only genuinely absent lastmods do.
_MIN_LASTMOD_COVERAGE = 0.5


def check_sitemap_health(
    sitemap: SitemapResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    # -- No sitemap at all -----------------------------------------------------
    if not sitemap.found:
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="No sitemap discovered at any conventional location",
            severity="high",
            evidence=(
                "Neither robots.txt nor the conventional paths "
                "(/sitemap.xml, /sitemap_index.xml, /sitemap-index.xml, "
                "/sitemap1.xml) returned a parseable sitemap. Crawlers fall "
                "back to link-graph discovery, which misses orphaned pages and "
                "cannot prioritise updates."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Publish /sitemap.xml (or an index that points at per-section "
                    "sitemaps) and declare its URL in robots.txt via 'Sitemap:'."
                ),
                priority="high",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
        ))
        counter += 1
        return findings, counter

    # -- Sparse lastmod --------------------------------------------------------
    if sitemap.entries and sitemap.lastmod_coverage < _MIN_LASTMOD_COVERAGE:
        with_stamps = len(sitemap.entries_with_lastmod)
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Sitemap entries mostly omit <lastmod>",
            severity="medium",
            evidence=(
                f"{with_stamps}/{len(sitemap.entries)} entries in the sitemap "
                f"carry a <lastmod> value (coverage "
                f"{sitemap.lastmod_coverage:.0%}). Crawlers cannot tell which "
                f"pages have changed without it and either re-fetch everything "
                f"on a slow cadence or nothing at all."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Emit <lastmod> for every <url> in the sitemap using the "
                    "page's true modification time."
                ),
                priority="medium",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=tuple(sitemap.sources_fetched[:3]),
        ))
        counter += 1

    # -- Parse errors ----------------------------------------------------------
    if sitemap.errors:
        first_error = sitemap.errors[0][:200]
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Sitemap fetched but did not parse cleanly",
            severity="medium",
            evidence=(
                f"{len(sitemap.errors)} error(s) surfaced while parsing "
                f"the sitemap. First: {first_error!r}. Partial data reaches "
                f"consumers - some URLs get indexed, others silently do not."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Fix the sitemap XML: validate against sitemaps.org's "
                    "schema and confirm the file is served with a correct XML "
                    "content type."
                ),
                priority="medium",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=tuple(sitemap.sources_fetched[:3]),
        ))
        counter += 1

    return findings, counter
