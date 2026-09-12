"""Verifying the external profiles a site declares about itself.

This is the slice of the brief's Appendix D ("agreement across the web") that
can be checked without a search provider. The site nominates its own
corroborating sources in `Organization.sameAs`; each one is a URL, so each can
simply be fetched. A sameAs pointing at a dead page, or at a profile that never
mentions the brand, is a broken identity anchor - and it fails silently,
because nothing on the site itself looks wrong.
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


_ec = _load("t_ext_corr",
            _ROOT / "skills" / "freshness-corroboration" / "scripts" / "checks" / "external_corroboration.py")

from common.link_crawler import CrawlResult   # noqa: E402
from common.parse_html import parse           # noqa: E402

SEED = "https://acme-tools.test/"


def _crawl(sameas):
    urls = ", ".join(f'"{u}"' for u in sameas)
    html = ('<html><head><script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"Organization",'
            f'"name":"Acme Tools","sameAs":[{urls}]}}'
            '</script></head><body><h1>Acme Tools</h1><p>hello</p></body></html>')
    r = CrawlResult(seed=SEED)
    r.pages = {SEED: parse(html, SEED)}
    return r


class _FakeFetcher:
    """Returns canned responses so the test never touches the network."""
    def __init__(self, responses): self.responses = responses
    def get(self, url, **kw):
        return self.responses.get(url)


class _Resp:
    def __init__(self, status, body=""):
        self.status, self.body = status, body
        self.ok = 200 <= status < 300


def test_dead_sameas_profile_is_reported():
    crawl = _crawl(["https://linkedin.test/company/acme-tools"])
    fetcher = _FakeFetcher({"https://linkedin.test/company/acme-tools": _Resp(404)})
    findings, _ = _ec.check_sameas_profiles(crawl, fetcher, counter_start=1)
    assert len(findings) == 1
    assert findings[0].severity == "medium"
    assert "does not resolve" in findings[0].title


def test_profile_that_never_mentions_the_brand_is_reported_low():
    crawl = _crawl(["https://linkedin.test/company/someone-else"])
    fetcher = _FakeFetcher({
        "https://linkedin.test/company/someone-else": _Resp(200, "<html>Totally unrelated widgets</html>")})
    findings, _ = _ec.check_sameas_profiles(crawl, fetcher, counter_start=1)
    assert len(findings) == 1
    assert findings[0].severity == "low"        # a JS-rendered profile can trip this
    assert "never mentions the brand" in findings[0].title


def test_a_healthy_profile_produces_nothing():
    crawl = _crawl(["https://linkedin.test/company/acme-tools"])
    fetcher = _FakeFetcher({
        "https://linkedin.test/company/acme-tools": _Resp(200, "<html>Acme Tools official page</html>")})
    findings, _ = _ec.check_sameas_profiles(crawl, fetcher, counter_start=1)
    assert findings == []


def test_no_sameas_declared_is_not_this_check_s_problem():
    """entity_identity already reports a missing sameAs; this check must not
    double-report it."""
    findings, _ = _ec.check_sameas_profiles(_crawl([]), _FakeFetcher({}), counter_start=1)
    assert findings == []


def test_robots_disallowed_target_is_skipped_not_called_dead():
    """fetcher.get() returns None when robots forbids the fetch. That is absence
    of evidence, not a broken profile."""
    crawl = _crawl(["https://linkedin.test/company/acme-tools"])
    findings, _ = _ec.check_sameas_profiles(crawl, _FakeFetcher({}), counter_start=1)
    assert findings == []


def test_brand_tokens_ignore_boilerplate_words():
    t = _ec._brand_tokens("The Acme Tools Company Pvt Ltd India")
    assert "acme" in t and "tools" in t
    for junk in ("the", "company", "pvt", "ltd", "india"):
        assert junk not in t
