"""Triage a plain list of candidate URLs into suggested Step 3 conditions, using
measurements the engine already computes.

This flips the sourcing problem: instead of hunting for "a site that happens to
be an SPA shell," throw a wide net of real candidate URLs at this script and let
the numbers suggest which condition bucket each one belongs to. Review the
suggestions - the thresholds here are rough triage, not the calibrated
thresholds Step 3 is trying to produce - then promote the ones you confirm into
SITES in capture_research_corpus.py.

Input:  research/candidate_urls.txt - one URL per line, created on first run
         with instructions if it doesn't exist.
Output: prints a table, and writes research/triage_results.csv

Usage:
    python3 triage_candidates.py
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).parent / "brand-ai-readiness-audit"
sys.path.insert(0, str(ROOT))

from common.budget import Budget
from common.fetch import Fetcher
from common.parse_html import parse
from common.structured_data import extract as extract_structured_data

CANDIDATES_PATH = ROOT / "research" / "candidate_urls.txt"
RESULTS_CSV = ROOT / "research" / "triage_results.csv"

_PLACEHOLDER = """\
# One candidate URL per line. Lines starting with # are ignored.
# Fill this in from directory browsing (G2, Capterra, Product Hunt, Shopify
# showcases, Google Maps/Yelp category pages, blog aggregators) or from your
# own AI-citation-pairing research.
#
# https://example.com
"""


def suggest_condition(page, structured) -> tuple[str, str]:
    """Rough triage label + one-line reason. Not a calibrated verdict -
    Step 3's whole job is turning these guesses into measured thresholds."""
    reasons = []

    if page.has_empty_spa_root and page.text_to_code_ratio < 0.10:
        return "spa_shell", f"empty {page.empty_spa_roots[0]}, text_to_code_ratio={page.text_to_code_ratio:.4f}"

    if page.lang and not page.lang.lower().startswith("en"):
        reasons.append(f"lang={page.lang!r}")
        return "non_english", "; ".join(reasons)

    if page.word_count < 150:
        if page.image_count >= 3:
            return "thin_content_or_facts_in_images", f"word_count={page.word_count}, image_count={page.image_count} (check images manually)"
        return "thin_content", f"word_count={page.word_count}"

    important_types = {"Product", "Organization", "LocalBusiness", "Article", "BlogPosting"}
    if structured.has_type(*important_types) and not structured.invalid_blocks:
        return "ssr_valid_jsonld", f"valid types: {structured.types}"

    if structured.invalid_blocks:
        return "broken_structured_data", f"{len(structured.invalid_blocks)} invalid JSON-LD block(s)"

    return "uncertain", f"text_to_code_ratio={page.text_to_code_ratio:.4f}, word_count={page.word_count} - review manually"


def main() -> int:
    RESULTS_CSV.parent.mkdir(parents=True, exist_ok=True)

    if not CANDIDATES_PATH.exists():
        CANDIDATES_PATH.write_text(_PLACEHOLDER, encoding="utf-8")
        print(f"Created {CANDIDATES_PATH.relative_to(ROOT.parent)} - add candidate URLs, then rerun.")
        return 1

    urls = [
        line.strip()
        for line in CANDIDATES_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not urls:
        print("No candidate URLs found - add some to research/candidate_urls.txt.")
        return 1

    budget = Budget(per_origin_delay=0.5, max_pages=200, total_seconds=600)
    fetcher = Fetcher(budget)

    rows = []
    print(f"{'URL':<45} {'SUGGESTED CONDITION':<32} REASON")
    print("-" * 110)

    for url in urls:
        result = fetcher.get(url)
        if result is None:
            print(f"{url:<45} {'SKIPPED':<32} robots-disallowed or budget exhausted")
            rows.append({"url": url, "condition": "skipped", "reason": "robots-disallowed or budget exhausted"})
            continue
        if not result.ok:
            print(f"{url:<45} {'FAILED':<32} status={result.status} error={result.error}")
            rows.append({"url": url, "condition": "failed", "reason": f"status={result.status} error={result.error}"})
            continue

        page = parse(result.body, result.final_url, status=result.status)
        structured = extract_structured_data(page.soup)
        condition, reason = suggest_condition(page, structured)

        print(f"{url:<45} {condition:<32} {reason}")
        rows.append({
            "url": url,
            "final_url": result.final_url,
            "condition": condition,
            "reason": reason,
            "text_to_code_ratio": round(page.text_to_code_ratio, 5),
            "word_count": page.word_count,
            "image_count": page.image_count,
            "lang": page.lang,
            "jsonld_types": ";".join(structured.types),
            "jsonld_invalid_count": len(structured.invalid_blocks),
        })

    with RESULTS_CSV.open("w", newline="", encoding="utf-8") as fh:
        fieldnames = ["url", "final_url", "condition", "reason", "text_to_code_ratio",
                      "word_count", "image_count", "lang", "jsonld_types", "jsonld_invalid_count"]
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nWrote {len(rows)} rows to {RESULTS_CSV.relative_to(ROOT.parent)}")
    print("Review, then copy confirmed entries into SITES in capture_research_corpus.py.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
