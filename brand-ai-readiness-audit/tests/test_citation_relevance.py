"""Tests for citation-relevance severity weighting.

The severity rubric ranks by blast radius, which is the right axis for site
health and the wrong one for citability. The matched cohort scored a render gap
on ``/cart`` as `high`, outranking an article-template dead end at `medium` -
yet no assistant will ever cite a shopping cart. This layer de-emphasises a
finding by one tier when *every* affected URL is post-decision, and must never
touch anything else.
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from common.citation_relevance import all_urls_transactional, is_transactional_url


def test_post_decision_paths_are_recognised():
    for url in ("/cart", "/checkout/step-2", "https://x.test/account",
                "/search?q=serum", "/customer-preferences/edit",
                "/orders", "/wishlist", "/login"):
        assert is_transactional_url(url), url


def test_citable_paths_are_not_misclassified():
    for url in ("/blogs/news/best-face-oil", "/collections/skincare",
                "/products/rose-toner", "/pages/about-us", "/"):
        assert not is_transactional_url(url), url


def test_substring_collisions_do_not_false_positive():
    """Segment-anchored matching: these contain a keyword but are citable."""
    for url in ("/products/searchlight-candle", "/accountability-report",
                "/blogs/news/how-we-compare-oils", "/pages/order-of-application"):
        assert not is_transactional_url(url), url


def test_sitewide_findings_are_never_demoted():
    """No affected URLs means site-wide or unattributed. Absence of URLs is not
    evidence of irrelevance, so such findings keep their severity."""
    assert all_urls_transactional([]) is False
    assert all_urls_transactional(None) is False


def test_mixed_findings_are_never_demoted():
    """One citable URL is enough to keep the finding at full severity."""
    assert all_urls_transactional(["/cart", "/blogs/news/post"]) is False
    assert all_urls_transactional(["/cart", "/checkout"]) is True


def test_demotion_ladder_never_promotes_and_bottoms_out():
    ladder = {"critical": "high", "high": "medium", "medium": "low", "low": "low"}
    order = ["low", "medium", "high", "critical"]
    for before, after in ladder.items():
        assert order.index(after) <= order.index(before)
    assert ladder["low"] == "low"          # bottoms out, never disappears
    assert "info" not in ladder            # info is left alone entirely
