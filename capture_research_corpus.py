"""Capture real-site HTML snapshots + a measurement CSV for the Step 3 calibration
corpus (Build Order Phase B).

Every page is fetched through common/fetch.py — the same code path the audit
uses at runtime — so raw HTML saved here is byte-identical to what the engine
actually sees. A fixture captured with curl or saved from a browser would carry
a different body (different Accept-Language, no robots gating, etc.) and would
quietly invalidate any threshold tuned against it later.

This is a throwaway research script, not shipped code. It never modifies the
audited sites (GET only, robots-gated, politeness delay - same Fetcher used
everywhere else in this codebase) and touches only sites you list below.

Fill in SITES with real sites from your own field research, then run:

    python3 capture_research_corpus.py

Output:
    brand-ai-readiness-audit/tests/fixtures/<condition>/<safe-name>.html
    brand-ai-readiness-audit/research/measurements.csv

Zip tests/fixtures/ and attach measurements.csv separately, per what Gemini asked for.
"""
from __future__ import annotations

import csv
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent / "brand-ai-readiness-audit"
sys.path.insert(0, str(ROOT))

from common.budget import Budget
from common.fetch import Fetcher
from common.parse_html import parse
from common.structured_data import extract as extract_structured_data

FIXTURES_DIR = ROOT / "tests" / "fixtures"
CSV_PATH = ROOT / "research" / "measurements.csv"

# ---------------------------------------------------------------------------
# Fill this in with real sites from your own field research (Build Order Step 3
# Phase A). `condition` should match the labels Phase B asks for - spa_shell,
# ssr_valid_jsonld, robots_blocked, thin_content, facts_in_images, non_english -
# or a new label if your research surfaces a condition not on that list.
#
# `paths` are page paths on that site worth capturing beyond the homepage - e.g.
# a specific product page, a page you saw an assistant cite or ignore. Leave it
# as [""] to capture only the homepage.
# ---------------------------------------------------------------------------
SITES: list[dict] = [
    # ssr_valid_jsonld — server-rendered pages carrying valid schema.org JSON-LD.
    # baccabucci is a Shopify store: low text_to_code_ratio coexists with rich
    # Product/Offer JSON-LD, i.e. a crawler still gets the facts. Deliberate
    # ground-truth-vs-signal check for the render_gap threshold.
    {"url": "https://baccabucci.com",       "condition": "ssr_valid_jsonld", "paths": ["", "/collections/men"]},
    {"url": "https://www.metroshoes.com",   "condition": "ssr_valid_jsonld", "paths": [""]},
    {"url": "https://theobroma.in",         "condition": "ssr_valid_jsonld", "paths": [""]},
    {"url": "https://basecamp.com",         "condition": "ssr_valid_jsonld", "paths": ["", "/pricing"]},
    {"url": "https://clickup.com",          "condition": "ssr_valid_jsonld", "paths": [""]},
    {"url": "https://asana.com",            "condition": "ssr_valid_jsonld", "paths": [""]},
    {"url": "https://www.wrike.com",        "condition": "ssr_valid_jsonld", "paths": [""]},
    {"url": "https://www.moonbakes.co.in",  "condition": "ssr_valid_jsonld", "paths": [""]},
    {"url": "https://www.d2cstory.com",     "condition": "ssr_valid_jsonld", "paths": [""]},
    {"url": "https://saastruecost.com",     "condition": "ssr_valid_jsonld", "paths": [""]},
    {"url": "https://crozdesk.com",         "condition": "ssr_valid_jsonld", "paths": [""]},
    {"url": "https://www.indianretailer.com","condition": "ssr_valid_jsonld", "paths": [""]},

    # spa_shell — the raw HTML is mostly scaffolding, real content arrives via
    # client JS. Triage ratios: linear 0.008/0.004, notion 0.011, nickyscafe
    # 0.001. All well inside the shell band (0.001-0.011).
    {"url": "https://linear.app",           "condition": "spa_shell",        "paths": ["", "/pricing"]},
    {"url": "https://www.notion.so",        "condition": "spa_shell",        "paths": [""]},
    {"url": "https://www.nickyscafe.in",    "condition": "spa_shell",        "paths": [""]},

    # broken_structured_data — JSON-LD is present but does not parse. Detector
    # should flag as invalid, not silently drop.
    {"url": "https://freshbakedgoodness.com","condition": "broken_structured_data", "paths": [""]},

    # thin_content — very few words on the page even though the HTML is
    # otherwise fine. Distinct condition from spa_shell (a shell has scaffolding
    # code; thin content is honest, just short).
    {"url": "https://freshbakedgoodness.com/order-online","condition": "thin_content", "paths": [""]},

    # ssr_no_jsonld — new label from research: heavy text (4569 words) with no
    # schema.org markup at all. Structured-data checks should score this as
    # missing, not broken.
    {"url": "https://doonbakers.com",       "condition": "ssr_no_jsonld",    "paths": [""]},

    # borderline_ratio — new label: ratio 0.038 sits inside the current
    # 0.02-0.06 gap. Included on purpose so the Step 3 calibration has a data
    # point between the two bands.
    {"url": "https://chennai.cakewalk.co.in","condition": "borderline_ratio", "paths": [""]},
]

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

    budget = Budget(per_origin_delay=0.5, max_pages=200, total_seconds=600)
    fetcher = Fetcher(budget)

    for site in SITES:
        base_url = site["url"].rstrip("/")
        condition = site["condition"]
        paths = site.get("paths", [""])
        out_dir = FIXTURES_DIR / condition
        out_dir.mkdir(parents=True, exist_ok=True)

        for path in paths:
            url = base_url + path
            print(f"Fetching {url} ...")
            result = fetcher.get(url)

            if result is None:
                print(f"  SKIPPED (robots-disallowed or budget exhausted)")
                rows.append({"url": url, "condition": condition, "status": "skipped_disallowed_or_budget"})
                continue

            if not result.ok:
                print(f"  FAILED  status={result.status} error={result.error}")
                rows.append({"url": url, "condition": condition, "status": f"failed:{result.error or result.status}"})
                continue

            html_path = out_dir / _safe_filename(url)
            html_path.write_text(result.body, encoding="utf-8")
            print(f"  saved -> {html_path.relative_to(ROOT)}")

            page = parse(result.body, result.final_url, status=result.status)
            structured = extract_structured_data(page.soup)

            row = {
                "url": url,
                "final_url": result.final_url,
                "condition": condition,
                "status": "ok",
                "http_status": result.status,
                "was_redirected": result.was_redirected,
                **page.measurements(),
                **structured.measurements(),
            }
            rows.append(row)
            for key in row:
                if key not in fieldnames:
                    fieldnames.append(key)

    with CSV_PATH.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)

    print(f"\nWrote {len(rows)} rows to {CSV_PATH.relative_to(ROOT.parent)}")
    print(f"Fixtures saved under {FIXTURES_DIR.relative_to(ROOT.parent)}/<condition>/")
    print(f"\nRobots/coverage notes: {fetcher.coverage_notes()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
