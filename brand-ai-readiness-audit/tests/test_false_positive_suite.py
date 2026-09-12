"""False-positive regression suite for the three risks raised in review of
the engagement-audit coverage-gap proposal:

1. A legally-required cookie-consent banner with a working one-click accept
   must be classified as ``consent-banner-blocking`` (low severity, friction-
   minimization advice) and must NEVER also fire the non-consent
   ``interstitial_gate`` finding or recommend removing the notice.
2. A page whose related-content module is injected by client-side JS only
   must be scored against whatever DOM it is actually given - a finding on
   the raw HTML (where the module really is empty) and a clean pass once the
   DOM reflects the post-render state, with no title/severity crossover.
3. An embedded chat widget with a session key persisted across page loads
   must pass; one with no persisted session anywhere must fail with its own
   ``chat_widget_persistence`` finding, never folded into the search-state
   check.

Run with: pytest tests/test_false_positive_suite.py
(from the marketplace root, with requirements-dev.txt installed)
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = _ROOT / "skills" / "engagement-audit" / "scripts"
_FIXTURES = Path(__file__).resolve().parent / "false-positive-suite"
for _p in (_ROOT, _SCRIPTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
sys.path.insert(0, str(_SCRIPTS))    # take precedence over any other skill's scripts/ dir

# Every skill vendors its own top-level ``checks`` package, so if another test
# module already imported e.g. freshness-corroboration's ``checks`` package,
# ``sys.modules['checks']`` would resolve to the wrong skill's package here.
# Purge any cached ``checks*`` modules before importing this skill's own.
for _mod_name in list(sys.modules):
    if _mod_name == "checks" or _mod_name.startswith("checks."):
        del sys.modules[_mod_name]

from common.link_crawler import CrawlResult
from common.parse_html import parse

from checks.chat_widget_persistence import check_chat_widget_persistence
from checks.content_end_orphaning import check_content_end_orphaning
from checks.interstitial_gate import check_interstitial_gate


def _read(name: str) -> str:
    return (_FIXTURES / name).read_text(encoding="utf-8")


def _crawl_result(pages: dict[str, str], *, rendered: bool = False) -> CrawlResult:
    """Build a CrawlResult straight from {url: html} - no network, no crawler.

    Every page maps to the default "/" template unless ``templates`` is set
    explicitly, which is exactly what these tests want: both fixture pages
    should be treated as one template so the majority-based checks compare
    them against each other.
    """
    parsed = {url: parse(html, url) for url, html in pages.items()}
    result = CrawlResult(seed=next(iter(pages)), pages=parsed)
    result.rendered = rendered
    return result


# ---------------------------------------------------------------------------
# Risk 1: GDPR-style cookie banner with a working one-click accept
# ---------------------------------------------------------------------------

def test_gdpr_cookie_banner_is_low_severity_consent_finding_not_removal_advice():
    html = _read("cookie_consent_banner.html")
    crawl_result = _crawl_result({"https://acme-example.com/": html})

    findings, counter = check_interstitial_gate(crawl_result, counter_start=1)

    assert len(findings) == 1, "exactly one finding: the consent classification"
    finding = findings[0]
    assert finding.title == "Consent/legal banner blocks content behind a full-viewport overlay"
    assert finding.severity == "low"
    assert counter == 2

    # Never told to remove the notice - only friction/scroll-lock minimization.
    # ("do not remove" is the correct clarifying phrasing the check itself
    # uses; what must never appear is an instruction to actually remove it.)
    action_text = f"{finding.suggested_action.summary} {finding.suggested_action.details or ''}".lower()
    assert "do not remove" in action_text
    assert "minimiz" in action_text or "friction" in action_text
    # Every occurrence of "remove" must be part of a "do not remove" negation -
    # never a bare instruction to remove the notice itself.
    assert action_text.count("remove") == action_text.count("do not remove")


def test_gdpr_cookie_banner_never_also_fires_non_consent_interstitial():
    html = _read("cookie_consent_banner.html")
    crawl_result = _crawl_result({"https://acme-example.com/": html})

    findings, _ = check_interstitial_gate(crawl_result, counter_start=1)

    titles = {f.title for f in findings}
    assert "Content is gated behind a blocking interstitial before it renders" not in titles


# ---------------------------------------------------------------------------
# Risk 2: related-content module injected by client-side JS only
# ---------------------------------------------------------------------------

def test_js_injected_related_content_fires_on_raw_html():
    raw_html = _read("related_content_js_injected_raw.html")
    crawl_result = _crawl_result({
        "https://blog.example.com/sourdough-history": raw_html,
        "https://blog.example.com/another-post": raw_html,
    }, rendered=False)

    findings, counter = check_content_end_orphaning(crawl_result, counter_start=1)

    assert len(findings) == 1
    finding = findings[0]
    assert finding.title.startswith("No related/next content after the article on template")
    # A raise to `high` was tried on cohort #1 evidence and reverted when
    # cohort #2 failed to replicate it (p=0.259). See findings.md, Finding 11.
    assert finding.severity == "medium"
    assert counter == 2


def test_js_injected_related_content_passes_once_rendered_dom_shows_the_links():
    rendered_html = _read("related_content_js_injected_rendered.html")
    crawl_result = _crawl_result({
        "https://blog.example.com/sourdough-history": rendered_html,
        "https://blog.example.com/another-post": rendered_html,
    }, rendered=True)

    findings, counter = check_content_end_orphaning(crawl_result, counter_start=1)

    assert findings == []
    assert counter == 1


def test_js_injected_related_content_defers_to_open_render_gap_finding():
    """When crawl-render-audit already flagged this template as a JS shell
    and no --render pass was performed, this check must not raise a second,
    duplicate-root-cause finding - it defers with an info-severity note."""
    raw_html = _read("related_content_js_injected_raw.html")
    crawl_result = _crawl_result({
        "https://blog.example.com/sourdough-history": raw_html,
        "https://blog.example.com/another-post": raw_html,
    }, rendered=False)

    render_gapped = {"/": "Render gap on template /: raw HTML carries little readable text"}
    findings, counter = check_content_end_orphaning(
        crawl_result, counter_start=1, render_gapped_templates=render_gapped,
    )

    assert len(findings) == 1
    finding = findings[0]
    assert finding.severity == "info"
    assert "Render gap on template /" in finding.evidence
    assert counter == 2


# ---------------------------------------------------------------------------
# Risk 3: chat widget with a persisted vs. non-persisted session
# ---------------------------------------------------------------------------

def test_chat_widget_with_persisted_session_passes():
    pages = {
        "https://acme-example.com/": _read("chat_widget_persisted_page1.html"),
        "https://acme-example.com/pricing": _read("chat_widget_persisted_page2.html"),
    }
    crawl_result = _crawl_result(pages)

    findings, counter = check_chat_widget_persistence(crawl_result, counter_start=1)

    assert findings == []
    assert counter == 1


def test_chat_widget_with_no_persisted_session_fires_its_own_finding():
    pages = {
        "https://acme-example.com/": _read("chat_widget_not_persisted_page1.html"),
        "https://acme-example.com/pricing": _read("chat_widget_not_persisted_page2.html"),
    }
    crawl_result = _crawl_result(pages)

    findings, counter = check_chat_widget_persistence(crawl_result, counter_start=1)

    assert len(findings) == 1
    finding = findings[0]
    assert finding.title == "Chat widget has no persisted session across page loads"
    assert finding.severity == "medium"
    assert counter == 2


# ---------------------------------------------------------------------------
# content_end_orphaning: a related module placed BEFORE a trailing paragraph
# ---------------------------------------------------------------------------

def test_related_module_before_a_trailing_paragraph_is_not_a_dead_end():
    """Worked example from the field corpus: blog.hubspot.com puts an
    <h2>Related Articles</h2> module inside <main>, then a "Jul 02, 2025"
    date paragraph after it. The positional "links after the last <p>" proxy
    saw zero onward links on a 10,500-word article. The page plainly has an
    onward path, so it must not be reported as a dead end."""
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    for p in (str(root), str(root / "skills" / "engagement-audit" / "scripts")):
        if p not in sys.path:
            sys.path.insert(0, p)
    from checks.content_end_orphaning import _has_related_module
    from common.parse_html import parse

    html = """<html><body><main>
      <p>Body paragraph one.</p><p>Body paragraph two.</p>
      <h2>Related Articles</h2>
      <a href="/a">One</a><a href="/b">Two</a><a href="/c">Three</a>
      <p>Jul 02, 2025</p>
    </main></body></html>"""
    page = parse(html, "https://blog.example.com/post")
    assert _has_related_module(page.soup.find("main")) is True


def test_a_content_heading_about_recommendations_is_not_a_related_module():
    """Guards the opposite error. An earlier, looser vocabulary matched the bare
    word "recommend" and fired on <h2>TL;DR Recommendations</h2> - a buying
    guide's own content - which would have suppressed genuine dead ends."""
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    for p in (str(root), str(root / "skills" / "engagement-audit" / "scripts")):
        if p not in sys.path:
            sys.path.insert(0, p)
    from checks.content_end_orphaning import _has_related_module
    from common.parse_html import parse

    html = """<html><body><main>
      <p>Intro.</p>
      <h2>TL;DR Recommendations</h2>
      <a href="/kb1">Keyboard A</a><a href="/kb2">Keyboard B</a>
      <p>Closing thoughts.</p>
    </main></body></html>"""
    page = parse(html, "https://guides.example.com/best-keyboards")
    assert _has_related_module(page.soup.find("main")) is False
