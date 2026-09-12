"""Capture real-site HTML snapshots + a measurement CSV for the Step 3
calibration corpus.

Every page is fetched through common/fetch.py - the same code path the audit
uses at runtime - so raw HTML saved here is byte-identical to what the engine
actually sees. A fixture captured with curl or saved from a browser would carry
a different body (different Accept-Language, no robots gating, etc.) and would
quietly invalidate any threshold tuned against it later.

This is a throwaway research script, not shipped code. It never modifies the
audited sites (GET only, robots-gated, politeness delay - same Fetcher used
everywhere else in this codebase) and touches only sites you list below.

    python3 capture_research_corpus.py

Output:
    brand-ai-readiness-audit/tests/fixtures/<condition>/<safe-name>.html
    brand-ai-readiness-audit/research/measurements.csv

--------------------------------------------------------------------------
WHY THIS CORPUS LOOKS THE WAY IT DOES (revision 2)
--------------------------------------------------------------------------
Revision 1 of this corpus was assembled by guessing which sites would exhibit
which rendering condition, and its "healthy" class was mostly D2C Shopify
storefronts. The Tier A citation study (research/tier_a_log.csv, 30
assistant-query pairs over 10 commercial queries) showed that reference class
was wrong: across 336 Google-ranked URLs, assistants cited only 27, an 8.0%
overlap, and *storefront* pages were the least-cited class of all. Calibrating
"this is what a healthy page looks like" against pages assistants demonstrably
ignore is calibrating against the wrong ground truth - which is why the tool
was reporting long problem lists for sites that are in fact highly visible.

Revision 2 therefore splits the corpus into a labelled contrast:

  citation_status="cited"    Pages an assistant VERIFIABLY cited in Tier A or
                             used as a correct-answer source in Tier B. These
                             are the positive control. A page in this class
                             that the audit reports as broken is a false
                             positive, by definition - an assistant read it
                             fine.

  citation_status="ignored"  Pages that ranked in Google's top 10 for the same
                             query and that NO assistant cited. These are the
                             contrast class. They are not automatically
                             "broken", but if a signal is diagnostic it should
                             fire more often here than in the cited class.

  citation_status="fixture"  Retained mechanism fixtures. No popular site in
                             the cited/ignored sets reliably exhibits invalid
                             JSON-LD or a true empty shell, so these small
                             sites stay in the corpus purely to keep evidence
                             under the spa_shell / thin_content /
                             broken_structured_data / ssr_no_jsonld /
                             borderline_ratio thresholds. Dropping them would
                             leave those constants with nothing behind them.

Two deliberate paired cases let a single domain act as its own control, which
removes "maybe that brand is just obscure" as an explanation:

  * forestessentialsindia.com  /about-us was cited by ChatGPT Search;
                               /facial-care.html ranked in Google's top 10 and
                               was cited by nobody.
  * greensoul.online           two /blogs/blog/... articles were cited by both
                               ChatGPT Search and Perplexity; the storefront
                               root ranked in Google's top 10 and was cited by
                               nobody.

`paths` are page paths worth capturing beyond the entry URL. Leave as [""] to
capture only the entry URL itself.
"""
from __future__ import annotations

import csv
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]   # <marketplace root>
sys.path.insert(0, str(ROOT))

from common.budget import Budget
from common.fetch import Fetcher
from common.parse_html import parse
from common.structured_data import extract as extract_structured_data

FIXTURES_DIR = ROOT / "tests" / "fixtures"
CSV_PATH = ROOT / "research" / "measurements.csv"

# ---------------------------------------------------------------------------
# POSITIVE CONTROL - pages an assistant verifiably cited.
# `evidence` names the row in research/tier_a_log.csv or tier_b_log.csv that
# proves the citation, so no entry here rests on anyone's impression.
# ---------------------------------------------------------------------------
CITED: list[dict] = [
    {"url": "https://zapier.com/blog/crm-for-real-estate",
     "paths": [""], "evidence": "tier_a CRM: cited by Perplexity and by Gemini (the only URL two assistants agreed on in that query)"},
    {"url": "https://www.rtings.com/keyboard/reviews/best/by-usage/programming",
     "paths": [""], "evidence": "tier_a keyboards: cited by Claude; also Google rank 1 - one of 27 URLs in the whole corpus that both surfaces agreed on"},
    {"url": "https://www.forbes.com/advisor/business/software/best-real-estate-crm",
     "paths": [""], "evidence": "tier_a CRM: cited by Perplexity"},
    {"url": "https://www.capterra.com/resources/crm-software-for-real-estate",
     "paths": [""], "evidence": "tier_a CRM: cited by Perplexity"},
    {"url": "https://blog.hubspot.com/sales/real-estate-crm",
     "paths": [""], "evidence": "tier_a CRM: cited by ChatGPT Search"},
    {"url": "https://www.freshworks.com/crm/industries/real-estate",
     "paths": [""], "evidence": "tier_a CRM: cited by Gemini via a #:~:text= fragment anchored to the literal string 'Starting price: $14.90/user/month'"},
    {"url": "https://www.followupboss.com/pricing",
     "paths": [""], "evidence": "tier_a CRM: cited by ChatGPT Search"},
    {"url": "https://www.hellobonsai.com/pricing",
     "paths": [""], "evidence": "tier_b Bonsai: all three assistants answered the free-trial question correctly from this page"},
    {"url": "https://support.wix.com/en/article/free-vs-premium-sites",
     "paths": [""], "evidence": "tier_b Wix: all three assistants answered the custom-domain question correctly from this page"},
    {"url": "https://www.zoho.com/crm/pricing.html",
     "paths": [""], "evidence": "tier_b Zoho CRM: pricing comparison was the correct-answer source for 2/3 assistants; tier_a CRM: zoho.com was ChatGPT's only Google-top-10 overlap"},
    {"url": "https://www.bajajfinserv.in/what-is-the-power-consumption-of-1-5-ton-ac",
     "paths": [""], "evidence": "tier_a air conditioners: cited by ChatGPT Search AND ranked in Google's top 10"},
    {"url": "https://www.nobroker.in/ac-services/1-5-ton-ac-power-consumption-acgd",
     "paths": [""], "evidence": "tier_a air conditioners: cited by ChatGPT Search AND ranked in Google's top 10"},
    {"url": "https://www.greensoul.online/blogs/blog/best-ergonomic-office-chairs-in-india-buying-guide",
     "paths": [""], "evidence": "tier_a office chairs: cited by ChatGPT Search AND Perplexity - PAIRED CONTROL against the same brand's storefront root below"},
    {"url": "https://www.forestessentialsindia.com/about-us",
     "paths": [""], "evidence": "tier_a skincare: cited by ChatGPT Search - PAIRED CONTROL against the same brand's /facial-care.html below"},
    {"url": "https://www.eurekaforbes.com/blog/guide-to-types-of-water-purifiers.html",
     "paths": [""], "evidence": "tier_a water purifiers: cited by Claude - the only brand-owned page cited in that query"},
    {"url": "https://www.indianretailer.com/article/fashion-beauty/beauty-wellness/top-herbal-personal-care-brands-india-natures-best-your-skin",
     "paths": [""], "evidence": "tier_a skincare: cited by ChatGPT Search"},
]

# ---------------------------------------------------------------------------
# CONTRAST CLASS - ranked by Google in the top 10 for the same query, cited by
# no assistant at all. `evidence` names the query and the rank position.
# ---------------------------------------------------------------------------
IGNORED: list[dict] = [
    {"url": "https://www.salesforce.com/in/crm/real-estate-crm",
     "paths": [""], "evidence": "tier_a CRM: Google rank 2, cited by none of ChatGPT Search / Perplexity / Gemini"},
    {"url": "https://www.leadsquared.com/real-estate-crm",
     "paths": [""], "evidence": "tier_a CRM: Google rank 8, cited by no assistant"},
    {"url": "https://www.quickbase.com/blog/the-best-crm-software-for-real-estate",
     "paths": [""], "evidence": "tier_a CRM: Google rank 10, cited by no assistant - an editorial page that was still ignored"},
    {"url": "https://www.nytimes.com/wirecutter/reviews/our-favorite-mechanical-keyboards",
     "paths": [""], "evidence": "tier_a keyboards: Google rank 9, cited by no assistant"},
    {"url": "https://www.tomshardware.com/best-picks/best-budget-mechanical-keyboards",
     "paths": [""], "evidence": "tier_a keyboards: Google rank 3, cited by no assistant"},
    {"url": "https://www.pcmag.com/picks/the-best-mechanical-keyboards",
     "paths": [""], "evidence": "tier_a keyboards: Google rank 7, cited by no assistant"},
    {"url": "https://deyga.in/collections/skin-care",
     "paths": [""], "evidence": "tier_a skincare: Google rank 1, cited by none of ChatGPT Search / Claude / Perplexity"},
    {"url": "https://juicychemistry.com/collections/best-sellers",
     "paths": [""], "evidence": "tier_a skincare: Google rank 4, cited by no assistant"},
    {"url": "https://www.forestessentialsindia.com/facial-care.html",
     "paths": [""], "evidence": "tier_a skincare: Google rank 7, cited by no assistant - PAIRED CONTROL against the same brand's /about-us above"},
    {"url": "https://www.greensoul.online",
     "paths": [""], "evidence": "tier_a office chairs: Google rank 2, cited by no assistant - PAIRED CONTROL against the same brand's blog above"},
    {"url": "https://www.wakefit.co/office-chairs",
     "paths": [""], "evidence": "tier_a office chairs: Google rank 7, cited by no assistant"},
    {"url": "https://cellbell.in/collections/office-chairs",
     "paths": [""], "evidence": "tier_a office chairs: Google rank 4, cited by no assistant"},
    {"url": "https://www.optimumnutrition.co.in/collections/weight-gainer",
     "paths": [""], "evidence": "tier_a mass gainers: Google rank 3, cited by no assistant"},
    {"url": "https://labradanutrition.in/collections/weight-gainers",
     "paths": [""], "evidence": "tier_a mass gainers: Google rank 5, cited by no assistant"},
]

# ---------------------------------------------------------------------------
# MECHANISM FIXTURES - retained from revision 1. These are the only evidence
# behind the render_gap / structured_data thresholds, so they stay even though
# they are small sites. Measurements from revision 1 are in the comments.
# ---------------------------------------------------------------------------
FIXTURES: list[dict] = [
    {"url": "https://linear.app", "condition": "spa_shell", "paths": ["", "/pricing"],
     "evidence": "rev1: root ratio 0.0081/1673 words, /pricing ratio 0.0036/404 words - the cleanest true shell in the corpus"},
    {"url": "https://www.notion.com", "condition": "spa_shell", "paths": [""],
     "evidence": "rev1: ratio 0.0106/404 words, empty #__next root"},
    {"url": "https://freshbakedgoodness.com", "condition": "broken_structured_data", "paths": [""],
     "evidence": "rev1: 1 JSON-LD block present, 1 invalid - the only unparseable JSON-LD in the corpus"},
    {"url": "https://freshbakedgoodness.com/order-online", "condition": "thin_content", "paths": [""],
     "evidence": "rev1: ratio 0.0019/146 words - honest short page, not a shell"},
    {"url": "https://doonbakers.com", "condition": "ssr_no_jsonld", "paths": [""],
     "evidence": "rev1: 4569 words of server-rendered text with zero schema.org markup"},
    {"url": "https://chennai.cakewalk.co.in", "condition": "borderline_ratio", "paths": [""],
     "evidence": "rev1: ratio 0.0375/604 words - deliberately between the bands"},
]

SITES: list[dict] = (
    [{**s, "condition": "cited_reference", "citation_status": "cited"} for s in CITED]
    + [{**s, "condition": "ranked_but_ignored", "citation_status": "ignored"} for s in IGNORED]
    + [{**s, "citation_status": "fixture"} for s in FIXTURES]
)

_SAFE_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _safe_filename(url: str) -> str:
    name = url.split("://", 1)[-1]
    name = _SAFE_RE.sub("_", name).strip("_")
    return (name[:150] or "page") + ".html"


def main() -> int:
    if not SITES:
        print("SITES is empty - edit capture_research_corpus.py and add real sites first.")
        return 1

    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)

    fieldnames: list[str] = []
    rows: list[dict] = []

    budget = Budget(per_origin_delay=0.5, max_pages=200, total_seconds=900)
    fetcher = Fetcher(budget)

    for site in SITES:
        base_url = site["url"].rstrip("/")
        condition = site["condition"]
        citation_status = site["citation_status"]
        evidence = site.get("evidence", "")
        paths = site.get("paths", [""])
        out_dir = FIXTURES_DIR / condition
        out_dir.mkdir(parents=True, exist_ok=True)

        for path in paths:
            url = base_url + path
            print(f"[{citation_status:8s}] {url} ...")
            result = fetcher.get(url)

            base_row = {
                "url": url,
                "condition": condition,
                "citation_status": citation_status,
                "evidence": evidence,
            }

            if result is None:
                print("  SKIPPED (robots-disallowed or budget exhausted)")
                rows.append({**base_row, "status": "skipped_disallowed_or_budget"})
                continue

            if not result.ok:
                print(f"  FAILED  status={result.status} error={result.error}")
                rows.append({**base_row, "status": f"failed:{result.error or result.status}",
                             "http_status": result.status})
                continue

            html_path = out_dir / _safe_filename(url)
            html_path.write_text(result.body, encoding="utf-8")

            page = parse(result.body, result.final_url, status=result.status)
            structured = extract_structured_data(page.soup)
            m = page.measurements()
            print(f"  ok  ratio={m['text_to_code_ratio']} words={m['word_count']} "
                  f"jsonld={structured.measurements()['jsonld_block_count']}")

            row = {
                **base_row,
                "final_url": result.final_url,
                "status": "ok",
                "http_status": result.status,
                "was_redirected": result.was_redirected,
                **m,
                **structured.measurements(),
            }
            rows.append(row)
            for key in row:
                if key not in fieldnames:
                    fieldnames.append(key)

    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)

    with CSV_PATH.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)

    ok = [r for r in rows if r.get("word_count") is not None]
    print(f"\nWrote {len(rows)} rows ({len(ok)} fetched ok) to {CSV_PATH.relative_to(ROOT.parent)}")
    print(f"Fixtures saved under {FIXTURES_DIR.relative_to(ROOT.parent)}/<condition>/")
    print(f"\nRobots/coverage notes: {fetcher.coverage_notes()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
