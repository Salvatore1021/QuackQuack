"""Summarise access_screen.csv: how often is each access-layer block present
among domains assistants ignored, versus domains they cited?

Prints prevalence with the denominator visible, because the whole point of the
screen is that a raw count of blocked sites means nothing without one.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

SRC = Path(__file__).parent / "access_screen.csv"


def main() -> int:
    rows = list(csv.DictReader(SRC.open(encoding="utf-8")))
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[r["class"]].append(r)

    print(f"{'class':14s} {'n':>4s} {'reachable':>10s} "
          f"{'AI-blocked':>12s} {'  critical':>11s} {'WAF-block':>11s}")
    print("-" * 68)
    for cls in ("ignored_only", "cited_only", "mixed"):
        g = groups.get(cls, [])
        if not g:
            continue
        reachable = [r for r in g if r["robots"] in ("ok", "generic_denied")]
        ai = [r for r in reachable if r["ai_blocked"] not in ("", "0")]
        crit = [r for r in reachable if r["ai_tier"] == "critical"]
        waf = [r for r in g if r["waf_block"] == "True"]
        n = len(g)
        rn = len(reachable) or 1
        print(f"{cls:14s} {n:>4d} {len(reachable):>10d} "
              f"{len(ai):>5d} ({100*len(ai)/rn:4.1f}%) "
              f"{len(crit):>3d} ({100*len(crit)/rn:4.1f}%) "
              f"{len(waf):>3d} ({100*len(waf)/n:4.1f}%)")

    print("\nDomains blocking ALL five citation-critical crawlers:")
    for r in sorted(rows, key=lambda r: r["domain"]):
        if r["ai_tier"] == "critical":
            print(f"  [{r['class']:12s}] {r['domain']:38s} {r['ai_blocked']} blocked")

    print("\nDomains serving browsers but refusing an honest non-browser client:")
    for r in sorted(rows, key=lambda r: r["domain"]):
        if r["waf_block"] == "True":
            print(f"  [{r['class']:12s}] {r['domain']:38s} "
                  f"browser={r['browser_status']} auditor={r['auditor_status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
