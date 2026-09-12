"""Prevalence screen: how often does the access layer block assistants, across
every domain in tier_a_log.csv?

The full audit answers "what is wrong with this one site". This answers a
different question that needs a denominator: **among the domains assistants
ignored, how many were mechanically unable to be cited?** - and, as the
control, how often the same blocks appear among domains that *were* cited.

Two access-layer conditions are screened, both cheap (3 requests per domain):

1. robots.txt directives naming AI answer-engine crawlers (the
   ``ai_crawler_block`` condition in crawl-render-audit).
2. UA-conditional serving: a browser gets 2xx where an honest non-browser
   client gets 401/403/429 (the ``bot_hostile_edge`` condition).

This is a research script, not shipped code. GET-only, one root URL per domain,
bounded concurrency across *different* origins so no single host is hammered.

    python screen_access_layer.py            # writes access_screen.csv
"""
from __future__ import annotations

import csv
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "skills" / "crawl-render-audit" / "scripts"))

from checks.crawlability import AI_CRAWLER_AGENTS, _CITATION_CRITICAL  # noqa: E402
from common.fetch import BROWSER_PROBE_USER_AGENT, DEFAULT_USER_AGENT  # noqa: E402

OUT = Path(__file__).parent / "access_screen.csv"
TIMEOUT = 12


def _domain(url: str) -> str:
    if "://" not in url:
        url = "https://" + url
    return urlsplit(url).netloc.lower()


def load_domains() -> dict[str, str]:
    """domain -> class, one of ignored_only / cited_only / mixed."""
    rows = list(csv.DictReader(
        open(Path(__file__).parent / "tier_a_log.csv", encoding="utf-8")))
    ign: dict[str, set] = defaultdict(set)
    cit: dict[str, set] = defaultdict(set)
    for r in rows:
        for u in filter(None, r["ignored"].split(";")):
            ign[_domain(u)].add(r["query"])
        for u in filter(None, r["cited_urls"].split(";")):
            cit[_domain(u)].add(r["query"])
    out = {}
    for d in set(ign) | set(cit):
        if d in ign and d in cit:
            out[d] = "mixed"
        elif d in ign:
            out[d] = "ignored_only"
        else:
            out[d] = "cited_only"
    return out


def screen(item: tuple[str, str]) -> dict:
    domain, cls = item
    origin = f"https://{domain}"
    row = {"domain": domain, "class": cls, "robots": "", "ai_blocked": "",
           "ai_tier": "", "browser_status": "", "auditor_status": "",
           "waf_block": "", "note": ""}
    try:
        resp = requests.get(origin + "/robots.txt",
                            headers={"User-Agent": BROWSER_PROBE_USER_AGENT},
                            timeout=TIMEOUT)
        if 200 <= resp.status_code < 300:
            rp = RobotFileParser()
            rp.parse(resp.text.splitlines())
            generic_ok = rp.can_fetch(DEFAULT_USER_AGENT, origin + "/")
            blocked = [a for a in AI_CRAWLER_AGENTS
                       if not rp.can_fetch(a, origin + "/")]
            crit = [a for a in _CITATION_CRITICAL if a in blocked]
            row["robots"] = "ok" if generic_ok else "generic_denied"
            row["ai_blocked"] = len(blocked)
            row["ai_tier"] = ("critical" if len(crit) == len(_CITATION_CRITICAL)
                              else "high" if blocked else "")
        else:
            row["robots"] = f"http_{resp.status_code}"
    except Exception as exc:
        row["robots"] = "unreachable"
        row["note"] = type(exc).__name__

    for key, ua in (("browser_status", BROWSER_PROBE_USER_AGENT),
                    ("auditor_status", DEFAULT_USER_AGENT)):
        try:
            row[key] = requests.get(origin + "/", headers={"User-Agent": ua},
                                    timeout=TIMEOUT, allow_redirects=True).status_code
        except Exception:
            row[key] = 0

    b, a = row["browser_status"], row["auditor_status"]
    row["waf_block"] = bool(isinstance(b, int) and isinstance(a, int)
                            and 200 <= b < 300 and a in (401, 403, 429))
    return row


def main() -> int:
    domains = load_domains()
    print(f"screening {len(domains)} domains ...")
    with ThreadPoolExecutor(max_workers=10) as pool:
        rows = list(pool.map(screen, sorted(domains.items())))
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows -> {OUT.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
