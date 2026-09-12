"""A page that IS linked but simply was not walked must not be called orphaned.

Across 47 audit reports the orphan finding fired at a 106% rate - more than one
per site, on essentially every site. The cause was methodological: the
breadth-first walk is capped at ``max_pages * nav_share`` (half the budget, so
7 pages at the default 15), and every template sampled by sitemap fill after
that carries ``depth == -1`` **by construction**. The check read that as "no
internal link points here" and said so in its evidence, which was simply untrue
for most of the pages it named.

The fix consults the link graph the crawl already collected. These tests pin
both directions: a linked-but-unwalked page is not an orphan, an unlinked one
still is.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod

_orphan = _load("t_orphaned_pages",
                _ROOT / "skills" / "crawl-render-audit" / "scripts" / "checks" / "orphaned_pages.py")

from common.link_crawler import CrawlResult          # noqa: E402
from common.parse_html import parse                  # noqa: E402

SEED = "https://shop.test/"


def _page(url, links=()):
    anchors = "".join(f'<a href="{h}">x</a>' for h in links)
    return parse(f"<html><body><h1>t</h1><p>body</p>{anchors}</body></html>", url)


def _crawl(pages, depths):
    r = CrawlResult(seed=SEED)
    r.pages = {u: p for u, p in pages.items()}
    r.depth = dict(depths)
    r.templates = {u: ("/blogs/*" if "/blogs/" in u else "/") for u in pages}
    return r


def test_linked_but_unwalked_pages_are_not_orphans():
    """The homepage links to both posts; the walk never reached them because the
    budget ran out. That is a crawl limit, not a site defect."""
    posts = ["https://shop.test/blogs/a", "https://shop.test/blogs/b"]
    pages = {SEED: _page(SEED, posts), posts[0]: _page(posts[0]), posts[1]: _page(posts[1])}
    crawl = _crawl(pages, {SEED: 0, posts[0]: -1, posts[1]: -1})
    findings, _ = _orphan.check_orphaned_pages(crawl, counter_start=1)
    assert findings == [], [f.title for f in findings]


def test_genuinely_unlinked_pages_are_still_reported():
    """Same shape, but nothing anywhere links to the posts."""
    posts = ["https://shop.test/blogs/a", "https://shop.test/blogs/b"]
    pages = {SEED: _page(SEED, ["https://shop.test/about"]),
             posts[0]: _page(posts[0]), posts[1]: _page(posts[1])}
    crawl = _crawl(pages, {SEED: 0, posts[0]: -1, posts[1]: -1})
    findings, _ = _orphan.check_orphaned_pages(crawl, counter_start=1)
    assert len(findings) == 1
    assert "is orphaned" in findings[0].title
    assert "no anchor on any page fetched" in findings[0].evidence


def test_evidence_no_longer_claims_more_than_it_checked():
    """The old wording asserted 'no internal link on the site points to them'.
    The crawl only sees the pages it fetched, so the claim must be scoped."""
    src = (_ROOT / "skills" / "crawl-render-audit" / "scripts" / "checks"
           / "orphaned_pages.py").read_text(encoding="utf-8")
    # The overclaim must be gone from the source entirely...
    assert "no internal link on the site" not in src
    # ...and the rendered evidence must scope the claim to what was fetched.
    # Asserted on the built string, not the source, because the f-string wraps
    # across lines and a source-substring check would be brittle.
    posts = ["https://shop.test/blogs/a", "https://shop.test/blogs/b"]
    pages = {SEED: _page(SEED, ["https://shop.test/about"]),
             posts[0]: _page(posts[0]), posts[1]: _page(posts[1])}
    crawl = _crawl(pages, {SEED: 0, posts[0]: -1, posts[1]: -1})
    findings, _ = _orphan.check_orphaned_pages(crawl, counter_start=1)
    assert "no anchor on any page fetched in this crawl" in findings[0].evidence
