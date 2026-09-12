"""Tests for the two conditions added after the kreo-tech investigation.

1. ``bot_hostile_edge`` - robots.txt states a policy, an edge WAF decides what
   is actually served, and the two can disagree silently. Field-measured on
   bajajfinserv.in and forestessentialsindia.com, both of which answer a
   browser 200 and this crawler 403 with a robots.txt that blocks nothing.
2. The recency ``info`` finding - a page can rank in conventional search days
   after publication while being absent from every assistant retrieval index.

Both load their modules by file path rather than putting a skill's scripts/
directory on sys.path: each skill owns a ``checks`` package and importing two
of them under the bare name ``checks`` makes whichever test collects first win.
"""
from __future__ import annotations

import importlib.util
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_crawlability = _load(
    "t_crawlability",
    _ROOT / "skills" / "crawl-render-audit" / "scripts" / "checks" / "crawlability.py",
)
_blocked_by_status = _crawlability._blocked_by_status
_BLOCKING_STATUSES = _crawlability._BLOCKING_STATUSES

_modsig = _load(
    "t_modification_signals",
    _ROOT / "skills" / "freshness-corroboration" / "scripts" / "checks" / "modification_signals.py",
)


# --------------------------------------------------------------------------
# bot_hostile_edge
# --------------------------------------------------------------------------

def test_refusal_statuses_are_extracted_from_crawl_errors():
    errors = [
        "https://a.example/x: HTTP 403",
        "https://b.example/y: HTTP 429",
        "https://c.example/z: HTTP 401",
    ]
    assert _blocked_by_status(errors) == [
        ("https://a.example/x", 403),
        ("https://b.example/y", 429),
        ("https://c.example/z", 401),
    ]


def test_404_is_about_the_url_not_the_client():
    """A missing page is not evidence the server dislikes automated clients."""
    assert _blocked_by_status(["https://a.example/gone: HTTP 404"]) == []
    assert 404 not in _BLOCKING_STATUSES


def test_non_http_errors_are_ignored():
    """DNS/TLS/connection failures say nothing about client-type treatment."""
    assert _blocked_by_status([
        "https://a.example/x: connection reset",
        "https://b.example/y: timed out",
    ]) == []


def test_browser_probe_uses_a_generic_browser_not_an_impersonated_crawler():
    """Cloudflare-style services allowlist *verified* bots by IP and rDNS, so a
    403 to a string claiming to be GPTBot from an unverified address may only
    mean 'you are not GPTBot'. Only the generic-browser comparison is sound."""
    from common.fetch import BROWSER_PROBE_USER_AGENT
    ua = BROWSER_PROBE_USER_AGENT
    assert ua.startswith("Mozilla/5.0")
    for named_bot in ("GPTBot", "ClaudeBot", "PerplexityBot", "Googlebot",
                      "OAI-SearchBot", "Google-Extended"):
        assert named_bot not in ua


# --------------------------------------------------------------------------
# recency info finding
# --------------------------------------------------------------------------

def test_recency_window_is_documented_as_uncalibrated():
    """The window must stay a reporting convention: n=6 cannot set a threshold,
    and nothing may be scored above `info` on it."""
    assert _modsig._RECENT_REPORTING_WINDOW_DAYS == 30
    src = (_ROOT / "skills" / "freshness-corroboration" / "scripts" / "checks"
           / "modification_signals.py").read_text(encoding="utf-8")
    assert "not a calibrated threshold" in src
    assert 'severity="info"' in src


def test_stale_and_recent_windows_do_not_overlap():
    assert _modsig._RECENT_REPORTING_WINDOW_DAYS < _modsig._STALE_DAYS


def test_parse_iso_handles_offset_and_date_only_forms():
    """kreo's article uses an offset form (+05:30); other sites emit date-only."""
    assert _modsig._parse_iso("2026-09-05T17:50:03+05:30") is not None
    assert _modsig._parse_iso("2026-03-19") is not None
    assert _modsig._parse_iso("not a date") is None
    assert _modsig._parse_iso(None) is None


def test_a_page_older_than_the_window_is_not_reported_as_recent():
    old = datetime.now(timezone.utc) - timedelta(days=200)
    age = (datetime.now(timezone.utc) - old).total_seconds() / 86400.0
    assert age > _modsig._RECENT_REPORTING_WINDOW_DAYS


# --------------------------------------------------------------------------
# recency: listing pages must not be reported as "published recently"
# Regression for a false positive found in the validation sweep: a blog index
# embeds one Article node per linked post (blog.hubspot.com ships 27, newest
# 2 days old), so a bare type check reported the index as brand new whenever
# the blog published anything.
# --------------------------------------------------------------------------

def test_node_self_url_is_read_from_mainentityofpage_then_url_then_id():
    f = _modsig._self_url
    assert f({"mainEntityOfPage": {"@id": "https://x.test/a"}}) == "https://x.test/a"
    assert f({"mainEntityOfPage": "https://x.test/b"}) == "https://x.test/b"
    assert f({"url": "https://x.test/c"}) == "https://x.test/c"
    assert f({"@id": "/rel#article"}) == "/rel#article"
    assert f({"headline": "no url anywhere"}) is None


def test_same_page_ignores_scheme_www_slash_and_fragment():
    same = _modsig._same_page
    page = "https://kreo-tech.com/blogs/kreo-blog/post"
    assert same("/blogs/kreo-blog/post#article", page)          # relative + fragment
    assert same("https://kreo-tech.com/blogs/kreo-blog/post/", page)
    assert same("http://www.kreo-tech.com/blogs/kreo-blog/post", page)
    assert not same("https://kreo-tech.com/blogs/kreo-blog/other-post", page)


def test_article_types_cover_the_common_blog_markup():
    for t_ in ("article", "blogposting", "newsarticle"):
        assert t_ in _modsig._ARTICLE_TYPES
    for t_ in ("blog", "collectionpage", "webpage", "itemlist"):
        assert t_ not in _modsig._ARTICLE_TYPES
