"""A seed on the apex domain must still see a sitemap that declares www URLs.

Found in the field on khoj.city. The seed ``https://khoj.city`` 301s to
``https://www.khoj.city``; the sitemap declares 1,050 ``www`` URLs. The crawler
derived its origin from the *requested* seed and filtered both the sitemap and
every internal link on an exact host match, so all 1,050 URLs read as off-site.
The result was a 6-page audit of a 1,050-page site that reported **no coverage
limitation at all** - 2 findings instead of 11.

Apex-to-www (and www-to-apex) redirects are extremely common, so this silently
crippled audits on a large fraction of real sites. These tests pin the matcher
in both directions and, importantly, pin that genuinely different sites are
still treated as different.
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from common.link_crawler import same_site


def test_apex_and_www_are_the_same_site():
    assert same_site("https://khoj.city/", "https://www.khoj.city/page")
    assert same_site("https://www.khoj.city/page", "https://khoj.city/")
    assert same_site("https://www.example.com", "https://www.example.com/deep/path")


def test_different_hosts_are_still_different_sites():
    assert not same_site("https://khoj.city/", "https://kakolis.com/")
    assert not same_site("https://example.com/", "https://notexample.com/")


def test_subdomains_other_than_www_stay_separate():
    """Only `www` is stripped. A real subdomain is a different property and must
    not be swept into the crawl scope."""
    assert not same_site("https://example.com/", "https://shop.example.com/")
    assert not same_site("https://example.com/", "https://account.example.com/")
    assert not same_site("https://blog.example.com/", "https://www.example.com/")


def test_scheme_is_still_part_of_identity():
    assert not same_site("http://example.com/", "https://example.com/")


def test_www_prefixed_sitemap_urls_survive_the_scope_filter():
    """The exact failure: apex seed, www sitemap entries."""
    seed = "https://khoj.city/"
    sitemap = [f"https://www.khoj.city/page-{i}" for i in range(1050)]
    kept = [u for u in sitemap if same_site(u, seed)]
    assert len(kept) == 1050


# ---------------------------------------------------------------------------
# The breadth-first walk must actually descend
# ---------------------------------------------------------------------------

def test_frontier_fan_out_is_bounded_so_the_walk_reaches_depth_3():
    """Without a per-page cap the walk never descends.

    A homepage links to 100+ pages, so the queue fills entirely with depth-1
    URLs and ``nav_cap`` is exhausted before a single depth-2 URL is dequeued.
    Measured across every audited site the depth distribution was always
    {-1, 0, 1}, which made two checks impossible to trigger:
    ``navigation_depth`` (needs depth >= 3) and ``visible_wayfinding``
    (needs depth >= 2) never fired once in 47 reports.

    With fan-out f and nav_cap 10 the walk reaches depths 0..3 only when f <= 2
    (1 + 2 + 4 + 3 = 10). A fan-out of 3 exhausts the cap at depth 2.
    """
    from common.link_crawler import _MAX_FRONTIER_LINKS_PER_PAGE as F
    nav_cap = 10
    reached, budget, width = 0, nav_cap, 1
    while budget > 0:
        take = min(width, budget)
        budget -= take
        if take:
            reached = max(reached, 0 if reached == 0 and width == 1 else reached)
        width *= F
        reached += 1
    assert F <= 2, f"fan-out {F} cannot reach depth 3 within nav_cap {nav_cap}"


def test_depth_ladder_is_consistent_with_the_checks_that_consume_it():
    """navigation_depth needs depth>=3, visible_wayfinding needs depth>=2.
    Both must be reachable with the shipped fan-out and default budget."""
    from common.link_crawler import _MAX_FRONTIER_LINKS_PER_PAGE as F
    nav_cap, budget, depth, width = 10, 10, 0, 1
    deepest = 0
    while budget > 0 and depth < 10:
        take = min(width, budget)
        if take == 0:
            break
        budget -= take
        deepest = depth
        depth += 1
        width *= F
    assert deepest >= 3, f"walk only reaches depth {deepest}; navigation_depth can never fire"
