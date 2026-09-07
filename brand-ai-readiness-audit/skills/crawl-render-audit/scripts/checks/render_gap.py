"""Render-gap detector: does the raw HTML a crawler receives carry the page's
real content, or an empty shell that only JavaScript fills in?

**Step 3 finding: text_to_code_ratio alone is not a diagnostic signal.** The
first-pass calibration (n=22, band 25x apart) turned out to be misleading once
the corpus was expanded. Measured on 22 real sites in
research/measurements.csv:

  spa_shell (n=4):          ratio 0.001-0.011, word_count 371-1673
  ssr_valid_jsonld (n=14):  ratio 0.008-0.249, word_count 539-4569
  thin_content (n=1):       ratio 0.002, word_count 146
  broken_structured_data:   ratio 0.021, word_count 227

The `ssr_valid_jsonld` band overlaps the `spa_shell` band from 0.008 to 0.011.
Sites like Bacca Bucci (Shopify), Metro Shoes (Nuxt), Asana (Next), Wrike
(Angular) all sit at ratio 0.008-0.015 with rich, valid, server-rendered
Product/Organization JSON-LD - a crawler that does not execute JS still
extracts the facts, because the meaningful text (word_count 1250-3341) is
present in the raw HTML alongside the framework's inline JS payload. Flagging
those as render-gap on the ratio alone was a 50% false positive rate on the
SSR bucket.

**Calibrated rule (both signals must fire):**

  critical:   ratio < CRITICAL_RATIO   AND word_count < CRITICAL_WORDS
  borderline: ratio < BORDERLINE_RATIO AND word_count < BORDERLINE_WORDS

Verified against the corpus: on the 14 ssr_valid_jsonld URLs this produces
zero critical or borderline findings; on the 4 spa_shell URLs the shell-like
pricing/marketing pages (linear.app/pricing, nickyscafe.in) surface
correctly, and linear.app root is (correctly) not flagged because its 1673
words of visible copy mean a crawler still reads it fine despite the low
ratio. See research/measurements.csv for the full table.
"""
from __future__ import annotations

from common.link_crawler import CrawlResult
from common.outcomes import FAIL, INSUFFICIENT_EVIDENCE, PASS, CheckOutcome
from common.schema import Finding, Report, SuggestedAction

__all__ = [
    "CRITICAL_RATIO",
    "CRITICAL_WORDS",
    "BORDERLINE_RATIO",
    "BORDERLINE_WORDS",
    "check_render_gap",
]

_CHECK = "render_gap"

#: Ratio band for a true shell. Chosen just below notion.com's 0.011 so the
#: shell band does not swallow the SSR band, which starts at 0.008.
CRITICAL_RATIO = 0.005

#: A page with fewer visible words than this, combined with a critical ratio,
#: is a shell. Chosen above nickyscafe.in's 371 and below theobroma.in's 539
#: so the smallest real SSR page in the corpus stays healthy.
CRITICAL_WORDS = 500

#: Suspicious-but-not-certain ratio. Above the SSR band's lower bound so it
#: cannot false-positive on legitimate Shopify/Next.js/Nuxt/Angular sites.
BORDERLINE_RATIO = 0.02

#: Same word-count floor for borderline as for critical: a page with plenty
#: of words is not gap-broken to a crawler, whatever the ratio.
BORDERLINE_WORDS = 500

#: Share of a template's sampled pages that must clear a band for the template
#: to be scored into it. A single thin page is not evidence of a template-wide
#: problem - some pages are legitimately short.
_MAJORITY = 0.5


def _is_critical(page) -> bool:
    return page.text_to_code_ratio < CRITICAL_RATIO and page.word_count < CRITICAL_WORDS


def _is_thin(page) -> bool:
    return page.text_to_code_ratio < BORDERLINE_RATIO and page.word_count < BORDERLINE_WORDS


def _verdict(pages: list) -> str:
    if not pages:
        return "healthy"
    critical_share = sum(1 for p in pages if _is_critical(p)) / len(pages)
    thin_share = sum(1 for p in pages if _is_thin(p)) / len(pages)
    if critical_share >= _MAJORITY:
        return "critical"
    if thin_share >= _MAJORITY:
        return "borderline"
    return "healthy"


def check_render_gap(
    crawl_result: CrawlResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int, list[CheckOutcome]]:
    """Return (findings, next_counter, outcomes). One finding per affected
    template, or one site-wide finding if every sampled template shows the
    render gap.

    Per severity-rubric.md: a site-wide render gap is `critical` ("Nothing
    downstream can compensate"); a single affected template is `high` ("a
    whole page type fails a funnel step"); a merely thin template is `medium`.
    Blast radius is what separates the tiers, so it is computed before any
    finding is built, not asserted per-page.
    """
    by_template = crawl_result.fetched_by_template()
    if not by_template:
        return [], counter_start, [CheckOutcome(
            check=_CHECK, condition="render_gap", status=INSUFFICIENT_EVIDENCE,
            detail="no pages fetched; cannot assess render gap.",
            scope="site", source_skill="crawl-render-audit",
        )]

    verdicts = {template: _verdict(pages) for template, pages in by_template.items()}
    counter = counter_start
    findings: list[Finding] = []
    outcomes: list[CheckOutcome] = []

    if verdicts and all(v == "critical" for v in verdicts.values()):
        all_pages = [p for pages in by_template.values() for p in pages]
        sample = sorted(all_pages, key=lambda p: p.text_to_code_ratio)[:6]
        samples = ", ".join(
            f"ratio={p.text_to_code_ratio:.4f}/words={p.word_count}" for p in sample
        )
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Site-wide render gap: raw HTML carries almost no readable text on any sampled page",
            severity="critical",
            evidence=(
                f"{len(all_pages)}/{len(all_pages)} sampled pages across all "
                f"{len(by_template)} known template(s) have text-to-code ratio "
                f"below {CRITICAL_RATIO} and fewer than {CRITICAL_WORDS} visible "
                f"words (lowest samples: {samples}). A crawler that does not "
                f"execute JavaScript sees an effectively empty page site-wide."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Server-render or statically generate the site so the initial "
                    "HTTP response carries the full text content, not an empty shell."
                ),
                priority="critical",
                details=(
                    "Move to a framework that ships HTML with content in the initial "
                    "response - Next.js in getServerSideProps/getStaticProps mode, "
                    "Nuxt with SSR, SvelteKit, Astro, or a plain server-rendered "
                    "template stack. Client-only React/Vue apps that hydrate an "
                    "empty <div id=\"app\"> are the failure pattern this catches."
                ),
                effort="platform-migration",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=tuple(p.url for p in sample),
        ))
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="render_gap", status=FAIL,
            detail=findings[-1].evidence, scope="site",
            finding_id=findings[-1].id, source_skill="crawl-render-audit",
        ))
        return findings, counter + 1, outcomes

    for template, verdict in verdicts.items():
        pages = by_template[template]
        if verdict == "healthy":
            sample = sorted(pages, key=lambda p: p.text_to_code_ratio)[:3]
            samples = ", ".join(
                f"ratio={p.text_to_code_ratio:.4f}/words={p.word_count}" for p in sample
            )
            outcomes.append(CheckOutcome(
                check=_CHECK, condition="render_gap", status=PASS,
                detail=(
                    f"template {template!r}: {len(pages)} sampled page(s) stay "
                    f"above the shell/thin thresholds (lowest samples: {samples})."
                ),
                scope=f"template:{template}", source_skill="crawl-render-audit",
            ))
            continue
        predicate = _is_critical if verdict == "critical" else _is_thin
        offenders = sorted(
            (p for p in pages if predicate(p)),
            key=lambda p: p.text_to_code_ratio,
        )
        samples = ", ".join(
            f"ratio={p.text_to_code_ratio:.4f}/words={p.word_count}" for p in offenders[:5]
        )
        severity = "high" if verdict == "critical" else "medium"
        threshold_desc = (
            f"ratio<{CRITICAL_RATIO} and words<{CRITICAL_WORDS}"
            if verdict == "critical" else
            f"ratio<{BORDERLINE_RATIO} and words<{BORDERLINE_WORDS}"
        )

        findings.append(Finding(
            id=Report.finding_id(counter),
            title=f"Render gap on template {template}: raw HTML carries little readable text",
            severity=severity,
            evidence=(
                f"{len(offenders)}/{len(pages)} sampled pages on template "
                f"{template!r} meet {threshold_desc} (samples: {samples})."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Server-render this template so the initial HTTP response "
                    "carries the full text content."
                    if verdict == "critical" else
                    "Check whether this template's primary content depends on "
                    "client-side JavaScript; consider server-rendering the first "
                    "meaningful paint."
                ),
                priority=severity,
                details=(
                    "Concretely: for this template, ensure the server response "
                    "contains the h1, the body copy, any structured data, and any "
                    "price/availability text - not just an empty <div> the client "
                    "framework fills in on mount. Frameworks that make this easy: "
                    "Next.js SSR/ISR, Nuxt, Astro, Remix, plain Django/Rails/Laravel."
                ),
                effort=("platform-migration" if verdict == "critical" else "template-change"),
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=tuple(p.url for p in offenders[:10]),
        ))
        outcomes.append(CheckOutcome(
            check=_CHECK, condition="render_gap", status=FAIL,
            detail=findings[-1].evidence, scope=f"template:{template}",
            finding_id=findings[-1].id, source_skill="crawl-render-audit",
        ))
        counter += 1

    return findings, counter, outcomes
