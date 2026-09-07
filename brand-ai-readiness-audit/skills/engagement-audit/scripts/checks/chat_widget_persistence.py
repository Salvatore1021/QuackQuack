"""Chat-widget persistence detector: does an embedded chat/AI-assistant
widget remember a visitor across page loads?

Distinct from `site_search.check_search_state_persistence`: a lost search
query costs a visitor one re-typed word, but a chat widget that discards an
in-progress conversation the moment a visitor clicks through to a second
page can discard several turns of context they already supplied - a
materially worse loss, with its own evidence string and severity rather
than a sub-bullet of the search check. This is the "no context retention"
failure mode `engagement-audit/SKILL.md` names as distinct from navigation
depth and dead ends.

Detection is necessarily a static approximation: this marketplace does not
execute the widget's own remote script or drive a real browser session, so
it cannot observe the widget's *actual* runtime behaviour. What it can
observe is whether the page's own inline bootstrap snippet - the part that
ships in the HTML before the widget's remote script ever loads - references
any session-identifying token (a cookie name, a localStorage key, or a URL
query param naming a session/conversation/visitor id) that a widget would
need in order to resume a prior session. Finding the same token referenced
on every sampled page carrying the widget is treated as evidence of
persistence; finding none anywhere is treated as evidence against it.
"""
from __future__ import annotations

import re

from common.link_crawler import CrawlResult
from common.parse_html import ParsedPage
from common.schema import Finding, Report, SuggestedAction

__all__ = ["check_chat_widget_persistence"]

#: Script-src substrings for common embedded chat/support-widget vendors.
_WIDGET_SRC_PATTERNS = (
    "widget.intercom.io", "js.intercomcdn.com",
    "js.driftt.com", "js.drift.com",
    "embed.tawk.to",
    "static.zdassets.com", "widget.zendesk.com",
    "js.hs-scripts.com",
    "widget.crisp.chat",
    "embed.chatwoot.com",
)

#: Fallback vocabulary for a custom/unbranded chat widget with no
#: recognisable vendor script - a generic launcher element instead.
_GENERIC_CHAT_VOCAB = (
    "chat-widget", "chat_widget", "livechat", "live-chat",
    "ai-assistant", "chatbot", "chat-launcher",
)

_PERSISTENCE_KEY_RES = (
    re.compile(r"localStorage\.(?:get|set)Item\(\s*['\"]([\w.\-]+)['\"]", re.IGNORECASE),
    re.compile(r"document\.cookie\s*=\s*['\"]([\w.\-]+)=", re.IGNORECASE),
    re.compile(r"[?&]([\w.\-]*(?:session|conversation|visitor)[\w.\-]*)=", re.IGNORECASE),
)

_MIN_TEMPLATE_SAMPLE = 1


def _widget_vendor(page: ParsedPage) -> str:
    if page.soup is None:
        return ""
    for script in page.soup.find_all("script"):
        src = (script.get("src") or "").lower()
        for pattern in _WIDGET_SRC_PATTERNS:
            if pattern in src:
                return pattern
    for el in page.soup.find_all(True):
        blob = " ".join([
            el.get("id") or "",
            " ".join(el.get("class") or []),
            el.get("aria-label") or "",
        ]).lower()
        if any(term in blob for term in _GENERIC_CHAT_VOCAB):
            return "generic-chat-widget"
    return ""


def _persistence_keys(page: ParsedPage) -> set[str]:
    if page.soup is None:
        return set()
    keys: set[str] = set()
    for script in page.soup.find_all("script"):
        text = script.string or script.get_text() or ""
        if not text:
            continue
        for regex in _PERSISTENCE_KEY_RES:
            keys.update(match.group(1) for match in regex.finditer(text))
    return keys


def check_chat_widget_persistence(
    crawl_result: CrawlResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    if not crawl_result.pages:
        return findings, counter

    by_vendor: dict[str, list[ParsedPage]] = {}
    for page in crawl_result.pages.values():
        vendor = _widget_vendor(page)
        if vendor:
            by_vendor.setdefault(vendor, []).append(page)

    for vendor, pages in sorted(by_vendor.items()):
        if len(pages) < _MIN_TEMPLATE_SAMPLE:
            continue
        keys_per_page = [_persistence_keys(p) for p in pages]
        common_keys = set.intersection(*keys_per_page)
        if common_keys:
            continue    # the same session-identifying token is referenced on every sampled page

        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Chat widget has no persisted session across page loads",
            severity="medium",
            evidence=(
                f"Chat widget ({vendor}) is present on {len(pages)}/"
                f"{len(pages)} sampled pages carrying it, but its inline "
                f"bootstrap snippet passes no persisted session key on any "
                f"of them - no cookie, localStorage key, or URL param "
                f"referencing a prior session is read or written before "
                f"the widget's own remote script loads. A visitor who "
                f"starts a conversation on one page and follows an in-body "
                f"link to another page arrives at a widget with no memory "
                f"of what they just asked."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Configure the chat widget to persist its session id "
                    "(a cookie or localStorage key the widget reads on "
                    "init) so a visitor's conversation survives navigation."
                ),
                priority="medium",
                details=(
                    "Most vendor widgets (Intercom, Drift, Zendesk, Crisp, "
                    "Chatwoot, tawk.to) support this out of the box via a "
                    "persistent visitor/user id passed to the widget's init "
                    "call. The common failure is re-initializing the widget "
                    "with a fresh anonymous id on every page load instead "
                    "of reusing the id already issued to that visitor."
                ),
                effort="quick-win",
            ),
            category="engagement",
            source_skill="engagement-audit",
            affected_urls=tuple(sorted(p.url for p in pages))[:10],
        ))
        counter += 1

    return findings, counter
