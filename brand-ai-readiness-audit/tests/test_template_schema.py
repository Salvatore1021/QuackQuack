"""Commercially important templates must declare their schema type.

This is the brief's own worked example - "No JSON-LD structured data on product
pages / Crawled 12 product pages; 0/12 contain schema.org markup" - and it was
not detected at all. The three pre-existing structured-data conditions are
site-wide: they pass as soon as *one* page anywhere carries markup, so a site
whose homepage declares an Organization while every product page ships nothing
read as healthy. Found on royalcanin.com: five product templates, no Product
markup anywhere, zero findings from the site-wide checks.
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


_sd = _load("t_structured_data",
            _ROOT / "skills" / "crawl-render-audit" / "scripts" / "checks" / "structured_data.py")

from common.link_crawler import CrawlResult   # noqa: E402
from common.parse_html import parse           # noqa: E402

PRODUCT_LD = ('<script type="application/ld+json">'
              '{"@context":"https://schema.org","@type":"Product","name":"Kibble",'
              '"offers":{"@type":"Offer","price":"499","priceCurrency":"INR"}}</script>')
ORG_LD = ('<script type="application/ld+json">'
          '{"@context":"https://schema.org","@type":"Organization","name":"Acme"}</script>')


def _crawl(pages: dict, templates: dict) -> CrawlResult:
    r = CrawlResult(seed="https://acme.test/")
    r.pages = pages
    r.templates = templates
    r.depth = {u: 1 for u in pages}
    return r


def _page(url, extra=""):
    return parse(f"<html><head><title>t</title>{extra}</head>"
                 f"<body><h1>h</h1><p>body</p></body></html>", url)


def test_product_template_without_product_markup_is_flagged():
    urls = [f"https://acme.test/products/p{i}" for i in range(3)]
    pages = {"https://acme.test/": _page("https://acme.test/", ORG_LD),
             **{u: _page(u) for u in urls}}
    templates = {"https://acme.test/": "/", **{u: "/products/*" for u in urls}}
    findings, _, _ = _sd.check_structured_data(_crawl(pages, templates), counter_start=1)
    hits = [f for f in findings if "structured data on template" in f.title]
    assert len(hits) == 1
    assert hits[0].severity == "high"
    assert "product" in hits[0].title


def test_site_wide_org_markup_does_not_excuse_a_bare_product_template():
    """The exact blind spot: homepage has Organization, so every site-wide
    condition passes, yet no product page carries Product markup."""
    urls = [f"https://acme.test/products/p{i}" for i in range(3)]
    pages = {"https://acme.test/": _page("https://acme.test/", ORG_LD),
             **{u: _page(u) for u in urls}}
    templates = {"https://acme.test/": "/", **{u: "/products/*" for u in urls}}
    findings, _, _ = _sd.check_structured_data(_crawl(pages, templates), counter_start=1)
    titles = " ".join(f.title for f in findings)
    assert "No Organization" not in titles          # site-wide check passes
    assert "structured data on template" in titles  # template check still fires


def test_product_template_with_product_markup_is_clean():
    urls = [f"https://acme.test/products/p{i}" for i in range(3)]
    pages = {u: _page(u, PRODUCT_LD + ORG_LD) for u in urls}
    templates = {u: "/products/*" for u in urls}
    findings, _, _ = _sd.check_structured_data(_crawl(pages, templates), counter_start=1)
    assert not [f for f in findings if "structured data on template" in f.title]


def test_templates_with_no_identifiable_purpose_are_left_alone():
    """A template that names itself neither product nor article is not flagged
    for missing a type nobody can say it needs."""
    urls = [f"https://acme.test/about/x{i}" for i in range(3)]
    pages = {u: _page(u, ORG_LD) for u in urls}
    templates = {u: "/about/*" for u in urls}
    findings, _, _ = _sd.check_structured_data(_crawl(pages, templates), counter_start=1)
    assert not [f for f in findings if "structured data on template" in f.title]


def test_single_page_template_is_not_enough_evidence():
    u = "https://acme.test/products/only-one"
    pages = {u: _page(u, ORG_LD)}
    findings, _, _ = _sd.check_structured_data(_crawl(pages, {u: "/products/*"}), counter_start=1)
    assert not [f for f in findings if "structured data on template" in f.title]
