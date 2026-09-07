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

from common.fetch import Fetcher
from common.link_crawler import CrawlResult, normalize_url
from common.schema import Finding, Report, SuggestedAction
from common.sitemap import SitemapResult, discover_sitemap_urls

__all__ = ["check_sitemap_health"]

#: Below this share of entries with a lastmod, freshness signals are too sparse
#: to be usable. 0.5 chosen so a site with a mix of tracked-and-untracked URLs
#: does not trigger the finding; only genuinely absent lastmods do.
_MIN_LASTMOD_COVERAGE = 0.5

#: How many sitemap URLs to spot-check for 404s beyond what the crawl already
#: fetched. Kept small so the health check does not double the audit's budget;
#: 5 chosen because a broken template usually 404s more than one URL, so even
#: a small sample catches it.
_SITEMAP_SPOT_CHECK_SAMPLE = 5

#: Below this failure share the finding does not fire - a single legacy 404
#: in a sitemap is common and worth ignoring, but a majority is either a
#: broken export or a stale sitemap.
_SITEMAP_404_MAJORITY = 0.4


def check_sitemap_health(
    sitemap: SitemapResult,
    crawl_result: CrawlResult,
    fetcher: Fetcher,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    # -- No sitemap at all -----------------------------------------------------
    if not sitemap.found:
        candidates = discover_sitemap_urls(fetcher, crawl_result.seed)
        candidate_list = ", ".join(candidates[:8]) + (", ..." if len(candidates) > 8 else "")
        error_note = (
            f" {len(sitemap.errors)} of those returned a server error rather "
            f"than a clean 404: {'; '.join(sitemap.errors[:3])}."
            if sitemap.errors else ""
        )
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="No sitemap discovered at any conventional location",
            severity="high",
            evidence=(
                f"Checked {len(candidates)} location(s) for a sitemap: "
                f"{candidate_list}. None returned a parseable <urlset> or "
                f"<sitemapindex> document (0/{len(candidates)} succeeded)."
                f"{error_note} Crawlers fall back to link-graph discovery, "
                f"which misses orphaned pages and cannot prioritise updates."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Publish /sitemap.xml (or an index that points at per-section "
                    "sitemaps) and declare its URL in robots.txt via 'Sitemap:'."
                ),
                priority="high",
                details=(
                    "Emit a <urlset> with a <url><loc><lastmod> for every "
                    "public page, then add to robots.txt:\n"
                    "    Sitemap: https://<host>/sitemap.xml\n"
                    "Most site generators have plugins that do this "
                    "automatically (Next.js next-sitemap, Hugo, Jekyll, "
                    "WordPress Yoast/RankMath, Shopify built-in)."
                ),
                effort="quick-win",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=tuple(candidates[:10]),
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
                details=(
                    "Format is W3C ISO-8601, e.g. 2026-09-01T14:32:00+00:00. "
                    "Source the value from the CMS's last-edit timestamp or "
                    "the file's git commit date - not the sitemap build time, "
                    "which would set every entry to 'now' and undermine the signal."
                ),
                effort="template-change",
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
                effort="quick-win",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=tuple(sitemap.sources_fetched[:3]),
        ))
        counter += 1

    # -- 404s in sitemap (spot-check) -----------------------------------------
    # Sample a few sitemap URLs the crawl did not already fetch and confirm
    # they resolve. This catches sitemaps that keep listing dead URLs long
    # after the pages were removed - a hygiene finding that also mildly
    # penalises crawl budgets on the consumer side.
    already_fetched = set(crawl_result.pages)
    unfetched = [u for u in sitemap.urls if normalize_url(u) not in already_fetched]
    if unfetched:
        sample_urls = unfetched[:_SITEMAP_SPOT_CHECK_SAMPLE]
        dead: list[tuple[str, str]] = []
        for url in sample_urls:
            if fetcher.budget.exhausted:
                break
            result = fetcher.get(url)
            if result is None:
                continue    # robots-blocked or over budget; not a 404
            if result.status == 404 or result.status in (410, 451):
                dead.append((url, f"HTTP {result.status}"))
            elif not result.ok and 400 <= result.status < 500:
                dead.append((url, f"HTTP {result.status}"))

        checked = len(sample_urls)
        if checked and len(dead) / checked >= _SITEMAP_404_MAJORITY:
            sample_lines = "; ".join(f"{u} {s}" for u, s in dead[:3])
            findings.append(Finding(
                id=Report.finding_id(counter),
                title="Sitemap advertises URLs that no longer resolve",
                severity="medium",
                evidence=(
                    f"{len(dead)}/{checked} sampled sitemap URLs returned a "
                    f"4xx (samples: {sample_lines}). Crawlers and assistants "
                    f"waste budget on the dead entries and treat the sitemap "
                    f"as unreliable."
                ),
                suggested_action=SuggestedAction(
                    summary=(
                        "Regenerate the sitemap from the live URL set after "
                        "every deploy so removed pages drop out immediately."
                    ),
                    priority="medium",
                    details=(
                        "Ideally the sitemap generator queries the same "
                        "content source as the live routing table; failing "
                        "that, add a post-deploy job that fetches every URL "
                        "in the sitemap and prunes any that 4xx."
                    ),
                    effort="template-change",
                ),
                category="discoverability",
                source_skill="crawl-render-audit",
                affected_urls=tuple(u for u, _ in dead[:10]),
            ))
            counter += 1

    return findings, counter
