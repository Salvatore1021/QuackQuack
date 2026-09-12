"""Step 2 acceptance check: the shared core engine, against local fixture sites."""
from __future__ import annotations

import sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # <marketplace root>
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))

import fixture_sites as fx
from common.budget import Budget
from common.fetch import Fetcher
from common.link_crawler import Crawler, derive_templates, normalize_url, sample_evenly
from common.parse_html import parse
from common.sitemap import fetch_sitemaps, parse_sitemap
from common.structured_data import extract

passed, failed = [], []

def check(name, fn):
    try:
        fn(); passed.append(name); print(f"  PASS  {name}")
    except Exception as exc:
        failed.append((name, f"{type(exc).__name__}: {exc}")); print(f"  FAIL  {name}: {exc}")

def fetcher(budget=None, **kw):
    b = budget or Budget(per_origin_delay=0.0, max_pages=200, total_seconds=60, **kw)
    return Fetcher(b)

GOOD, _s1, GOOD_H = fx.serve(fx.build_good())
SPA,  _s2, SPA_H  = fx.serve(fx.build_spa())
BLK,  _s3, BLK_H  = fx.serve(fx.build_blocked())
BRK,  _s4, BRK_H  = fx.serve(fx.build_broken())
R5XX, _s5, R5_H   = fx.serve(fx.build_robots_5xx())
GZ,   _s6, GZ_H   = fx.serve(fx.build_gzip_sitemap())

# ---------------------------------------------------------------- URL hygiene
def t_normalize():
    assert normalize_url("HTTP://Ex.COM:80/a//b/?utm_source=x&b=2&a=1#frag") == "http://ex.com/a/b?a=1&b=2"
    assert normalize_url("https://e.com/a/") == normalize_url("https://e.com/a")
    assert normalize_url("/p/x", base="https://e.com/c/y") == "https://e.com/p/x"
check("URL normalisation strips tracking, fragments, trailing slash", t_normalize)

def t_templates():
    urls = [f"http://e.com/p/item-{i}" for i in range(30)] + [
        "http://e.com/about", "http://e.com/contact", "http://e.com/"]
    t = derive_templates(urls)
    assert t["http://e.com/p/item-0"] == "/p/*", t["http://e.com/p/item-0"]
    assert t["http://e.com/about"] == "/about"
    assert t["http://e.com/"] == "/"
check("templates derived from corpus cardinality", t_templates)

def t_root_never_over_collapses():
    # Six named top-level sections. A count-only rule would render every one of
    # them "/*" and destroy all grouping below.
    urls = [f"http://e.com/{s}" for s in
            ("about", "blog", "shop", "help", "news", "careers")]
    t = derive_templates(urls)
    assert set(t.values()) == {f"/{s}" for s in ("about", "blog", "shop", "help", "news", "careers")}, t
    # ...but a site that genuinely puts many items at the root still collapses.
    many = [f"http://e.com/product-slug-{i:03d}" for i in range(40)]
    assert set(derive_templates(many).values()) == {"/*"}
check("first path level resists collapse unless genuinely an id space", t_root_never_over_collapses)

def t_shape_collapses_small_groups():
    # Only three siblings, so counting cannot decide - their shape can.
    urls = [f"http://e.com/x/velocity-x9-mens-{i}" for i in range(3)]
    assert set(derive_templates(urls).values()) == {"/x/*"}
    plain = ["http://e.com/x/red", "http://e.com/x/blue", "http://e.com/x/green"]
    assert set(derive_templates(plain).values()) == {"/x/red", "/x/blue", "/x/green"}
check("identifier-shaped siblings collapse below the count threshold", t_shape_collapses_small_groups)

def t_sampling():
    items = [f"http://e.com/p/{i:02d}" for i in range(20)]
    a, b = sample_evenly(items, 5), sample_evenly(list(reversed(items)), 5)
    assert a == b and len(a) == 5, (a, b)
    assert sample_evenly(items[:3], 5) == sorted(items[:3])
check("sampling deterministic and order-independent", t_sampling)

# ------------------------------------------------------------------- robots
def t_robots_disallow():
    f = fetcher()
    assert f.get(f"{BLK}/private/secret") is None
    assert f.budget.robots_disallowed == 1
    assert f.get(f"{BLK}/ok") is not None
    assert "/private/secret" not in BLK_H.hits, "disallowed path was actually requested"
check("robots.txt Disallow is obeyed and counted", t_robots_disallow)

def t_redirect_into_disallowed():
    f = fetcher()
    assert f.get(f"{BLK}/old").ok, "allowed redirect should follow"
    before = f.budget.robots_disallowed
    assert f.get(f"{BLK}/trap") is None, "redirect into a disallowed path must be refused"
    assert f.budget.robots_disallowed == before + 1
    assert "/private/secret" not in BLK_H.hits
check("redirect into a disallowed path is refused mid-chain", t_redirect_into_disallowed)

def t_robots_5xx():
    f = fetcher()
    assert f.get(f"{R5XX}/") is None, "unreadable robots (5xx) must fail closed"
    assert f.robots_for(f"{R5XX}/").unreadable
check("unreadable robots.txt (5xx) fails closed", t_robots_5xx)

def t_robots_cached():
    f = fetcher()
    for i in range(5):
        f.get(f"{GOOD}/p/running-0{i+1}")
    assert GOOD_H.hits.count("/robots.txt") == 1, GOOD_H.hits.count("/robots.txt")
check("robots.txt fetched once per origin", t_robots_cached)

# ------------------------------------------------------------------- parsing
def t_render_gap_separation():
    f = fetcher()
    good = parse(f.get(f"{GOOD}/p/running-01").body, f"{GOOD}/p/running-01")
    spa = parse(f.get(f"{SPA}/").body, f"{SPA}/")
    assert good.text_to_code_ratio > spa.text_to_code_ratio * 3, (
        good.text_to_code_ratio, spa.text_to_code_ratio)
    assert spa.has_empty_spa_root and "#root" in spa.empty_spa_roots
    assert not good.has_empty_spa_root
    assert spa.noscript_chars > 50 and good.noscript_chars == 0
    print(f"        ratios: server-rendered={good.text_to_code_ratio:.4f} spa={spa.text_to_code_ratio:.4f}")
check("render-gap measurements separate SSR from SPA shell", t_render_gap_separation)

def t_parse_details():
    f = fetcher()
    p = parse(f.get(f"{GOOD}/p/running-01").body, f"{GOOD}/p/running-01")
    assert p.title.startswith("Garuda")
    assert p.heading_texts(1) and p.word_count > 20 and p.sentence_count >= 2
    assert p.contains_text("Rs ") and not p.contains_text("application/ld+json")
    assert len(p.internal_links) >= 2
check("parsed page exposes title, headings, links, visible-text-only search", t_parse_details)

def t_non_html_skipped():
    f = fetcher()
    assert f.get(f"{GOOD}/logo.png") is None, "image extension should be filtered before the request"
check("non-HTML resources filtered", t_non_html_skipped)

# --------------------------------------------------------- structured data
def t_structured_data():
    f = fetcher()
    sd = extract(f.get(f"{GOOD}/p/running-01").body)
    assert sd.has_type("Product") and sd.has_type("Offer"), sd.types
    offers = sd.nodes_of_type("Offer")
    assert offers and offers[0]["priceCurrency"] == "INR"
    assert not sd.invalid_blocks
check("nested JSON-LD types found (Offer inside Product)", t_structured_data)

def t_invalid_jsonld_captured():
    f = fetcher()
    sd = extract(f.get(f"{BRK}/").body)
    assert len(sd.invalid_blocks) == 1, sd.measurements()
    assert "invalid JSON" in sd.invalid_blocks[0].error
    assert sd.has_type("Organization"), "valid sibling block must still be usable"
check("malformed JSON-LD captured, not swallowed", t_invalid_jsonld_captured)

# ------------------------------------------------------------------ sitemap
def t_sitemap():
    f = fetcher()
    r = fetch_sitemaps(f, GOOD + "/")
    assert r.found and len(r.entries) == 35, len(r.entries)
    assert r.lastmod_coverage == 1.0 and r.newest() is not None
check("sitemap parsed with lastmod coverage", t_sitemap)

def t_sitemap_gzip():
    f = fetcher()
    r = fetch_sitemaps(f, GZ + "/")
    assert r.found and len(r.entries) == 2, r.measurements()
    assert r.lastmod_coverage == 0.5
check("gzipped sitemap decompressed", t_sitemap_gzip)

def t_sitemap_xxe_refused():
    entries, nested, errors = parse_sitemap(
        b"<?xml version='1.0'?><!DOCTYPE x [<!ENTITY a 'b'>]><urlset/>", "test")
    assert not entries and errors and "refused" in errors[0]
    f = fetcher()
    r = fetch_sitemaps(f, BRK + "/")
    assert any("refused" in e for e in r.errors), r.errors
check("entity-expansion sitemap refused before parsing", t_sitemap_xxe_refused)

def t_sitemap_stops_probing():
    f = fetcher()
    fetch_sitemaps(f, GOOD + "/")
    assert GOOD_H.hits.count("/sitemap_index.xml") == 0, "kept probing after finding a sitemap"
check("stops probing conventional paths once one works", t_sitemap_stops_probing)

# ------------------------------------------------------------------ crawler
def t_crawl():
    f = fetcher(Budget(per_origin_delay=0.0, max_pages=30, total_seconds=60, max_depth=2))
    sm = fetch_sitemaps(f, GOOD + "/")
    res = Crawler(f).crawl(GOOD + "/", sitemap_urls=sm.urls, per_template=4)
    tmpl = res.fetched_by_template()
    # 30 product slugs collapse; 3 named categories correctly do not.
    assert "/p/*" in tmpl, list(tmpl)
    assert {"/c/running", "/c/trail", "/c/walking"} <= set(tmpl), list(tmpl)
    # per_template is a floor, not a cap: BFS runs before templates exist and its
    # pages are kept. What must hold is that no template is left unsampled.
    assert len(tmpl["/p/*"]) >= 4, len(tmpl["/p/*"])
    assert set(res.template_members()) - set(tmpl) == set(), "a template was left unsampled"
    assert len(res.pages) <= 30
    assert res.depth[normalize_url(GOOD + "/")] == 0
    # The orphan is in the sitemap but linked from nowhere, so its click depth is
    # genuinely unknown - recording it as 0 would falsely place it at the root.
    orphan = normalize_url(GOOD + "/orphan-page")
    assert orphan in res.pages, "template fill never reached the orphan page"
    assert res.depth[orphan] == -1, res.depth[orphan]
    print(f"        templates: { {k: len(v) for k, v in tmpl.items()} }")
check("crawl groups templates and records honest depth", t_crawl)

def t_crawl_deterministic():
    def run():
        f = fetcher(Budget(per_origin_delay=0.0, max_pages=25, total_seconds=60, max_depth=2))
        sm = fetch_sitemaps(f, GOOD + "/")
        return sorted(Crawler(f).crawl(GOOD + "/", sitemap_urls=sm.urls, per_template=3).pages)
    a, b = run(), run()
    assert a == b, f"crawl not reproducible: {set(a) ^ set(b)}"
check("two identical crawls sample identical pages", t_crawl_deterministic)

def t_budget_page_cap():
    f = fetcher(Budget(per_origin_delay=0.0, max_pages=8, total_seconds=60, max_depth=3))
    sm = fetch_sitemaps(f, GOOD + "/")
    res = Crawler(f).crawl(GOOD + "/", sitemap_urls=sm.urls)
    assert len(res.pages) <= 8, len(res.pages)
    assert res.stopped_early and "page cap" in res.stopped_early
check("page cap enforced and disclosed", t_budget_page_cap)

def t_budget_deadline():
    # Politeness delay makes the crawl slow enough that the deadline, not the page
    # cap or the site's size, is what stops it.
    b = Budget(per_origin_delay=0.25, max_pages=500, total_seconds=1.0, max_depth=3).start()
    f = Fetcher(b)
    started = time.monotonic()
    res = Crawler(f).crawl(GOOD + "/")
    assert time.monotonic() - started < 6.0, "overran the deadline badly"
    assert b.out_of_time, "should have run out of time"
    assert res.stopped_early and "deadline" in res.stopped_early, res.stopped_early
check("wall-clock deadline halts the crawl and is disclosed", t_budget_deadline)

def t_utf8_without_charset_header():
    f = fetcher()
    r = f.get(f"{GOOD}/utf8")
    assert "charset=" not in r.content_type, "fixture must omit charset to exercise the fallback"
    assert "₹5,499" in r.body and "मूल्य" in r.body, repr(r.body[:200])
    p = parse(r.body, f"{GOOD}/utf8")
    assert p.contains_text("₹5,499") and "à¤" not in p.visible_text, "text was mojibaked"
check("UTF-8 decoded correctly when no charset header is sent", t_utf8_without_charset_header)

def t_shared_deadline():
    deadline = time.time() + 0.6
    b = Budget.for_lane(deadline, per_origin_delay=0.0)
    assert 0 < b.remaining <= 0.6
    assert not b.can_afford(5.0), "pre-dispatch gating must refuse work that will not fit"
    time.sleep(0.7)
    assert b.out_of_time and "deadline" in b.reason_exhausted()
check("cross-process deadline gates pre-dispatch", t_shared_deadline)

def t_politeness():
    b = Budget(per_origin_delay=0.25, max_pages=4, total_seconds=30)
    f = Fetcher(b)
    started = time.monotonic()
    for i in range(1, 4):
        f.get(f"{GOOD}/p/running-0{i}")
    assert time.monotonic() - started >= 0.5, "politeness delay not applied"
    assert b.delay_seconds_paid > 0, "delay not charged to the budget"
check("politeness delay applied and charged to the budget", t_politeness)

# ------------------------------------------------------------- throughput
def t_throughput():
    f = fetcher()
    body = f.get(f"{GOOD}/p/running-01").body
    n = 60
    started = time.monotonic()
    for _ in range(n):
        p = parse(body, f"{GOOD}/p/running-01"); extract(p.soup); _ = p.text_to_code_ratio
    per_page = (time.monotonic() - started) / n
    budget = 210.0
    for rtt in (0.3, 0.8, 1.5):
        print(f"        rtt={rtt:.1f}s -> ~{int(budget / (rtt + per_page + 0.4))} pages in {budget:.0f}s")
    print(f"        local processing: {per_page*1000:.1f} ms/page")
    assert per_page < 0.05, f"parsing too slow: {per_page*1000:.0f} ms/page"
check("processing cost leaves network as the binding constraint", t_throughput)

print("\n" + "=" * 62)
for n, e in failed:
    print(f"  FAIL  {n}\n        {e}")
print(f"{len(passed)} passed, {len(failed)} failed")
sys.exit(1 if failed else 0)
