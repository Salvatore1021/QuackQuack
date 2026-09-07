"""Interstitial-gate detector: does something block the content before a
visitor (or a non-executing crawler that still parses the raw DOM) can read
it?

An AI assistant deep-links a visitor straight into an article or a product
page. If the very first thing rendered is a full-viewport overlay - an email
capture modal, an app-download nag, an unrelated sign-up wall - the visitor
never reaches the content the citation promised.

**Two classifications, not one.** A blocking overlay is not always a growth
tactic. A GDPR/CCPA cookie-consent banner or an age-verification gate is
often legally required, and telling a site to "remove" one would be actively
bad advice. So every detected overlay is routed into exactly one of:

* **`consent-banner-blocking`** - class/id/text matches consent or legal
  vocabulary (cookie, consent, gdpr, ccpa, privacy-notice, age-verif,
  age-gate, legal-notice). Severity is **low** when a one-click
  accept/dismiss control is reachable in the same HTML, **medium** when it
  is not (a consent banner a visitor cannot clear is worse than one that
  merely exists). `suggested_action` is restricted to minimizing friction
  and scroll-lock duration; it never recommends removing the notice.
* **`interstitial_gate`** - everything else (email capture, app-download
  nags, unrelated sign-up walls). Severity is **high** when the viewport is
  fully covered with scroll locked and no dismiss control is reachable,
  **medium** when dismissible but still rendered before content.
  `suggested_action` may recommend removing or deferring the gate.

Detection reads whatever DOM `crawl_result.pages[url].soup` already holds -
raw HTML by default, the Playwright-rendered DOM after a `--render` pass -
the same contract every other engagement-audit check follows. An overlay is
identified by `position: fixed`/`absolute` inline styling combined with
class/id vocabulary; scroll-lock is identified on `<body>`/`<html>` the same
way.
"""
from __future__ import annotations

import re
from typing import Optional

from common.link_crawler import CrawlResult
from common.parse_html import ParsedPage
from common.schema import Finding, Report, SuggestedAction

__all__ = ["check_interstitial_gate"]

_POSITION_RE = re.compile(r"position\s*:\s*(fixed|absolute)", re.IGNORECASE)
_ZINDEX_RE = re.compile(r"z-index\s*:\s*(\d+)", re.IGNORECASE)
_OVERFLOW_HIDDEN_RE = re.compile(r"overflow(?:-y)?\s*:\s*hidden", re.IGNORECASE)

#: Vocabulary that marks an element as an intentional overlay/gate rather
#: than an incidentally-fixed element (a sticky header, a floating chat
#: launcher). Requiring a vocabulary hit alongside the positioning signal
#: keeps this from false-positiving on every `position: fixed` navbar.
_OVERLAY_VOCAB = (
    "modal", "overlay", "popup", "pop-up", "interstitial", "lightbox",
    "dialog", "gate", "signup-modal", "newsletter",
    "cookie", "consent", "gdpr", "ccpa", "privacy-notice", "privacy_notice",
    "age-verif", "age_verif", "age-gate", "age_gate", "legal-notice", "legal_notice",
)

#: Subset of the vocabulary above that marks the overlay as a
#: consent/legal-compliance pattern rather than a growth interstitial.
_CONSENT_VOCAB = (
    "cookie", "consent", "gdpr", "ccpa", "privacy-notice", "privacy_notice",
    "age-verif", "age_verif", "age-gate", "age_gate", "legal-notice", "legal_notice",
)

#: Text/aria-label vocabulary that marks a control as a reachable dismiss
#: action (an accept button, a close icon with an accessible label).
_DISMISS_VOCAB = (
    "accept", "agree", "confirm", "dismiss", "got it", "i understand",
    "i agree", "allow all", "allow", "ok", "close", "no thanks", "continue",
)

_SCROLL_LOCK_CLASS_VOCAB = ("no-scroll", "noscroll", "modal-open", "overflow-hidden", "lock-scroll")


def _classes_and_id(el) -> str:
    classes = el.get("class") or []
    return " ".join([*classes, el.get("id") or ""]).lower()


def _has_dismiss_control(el) -> bool:
    for candidate in el.find_all(["button", "a", "input"]):
        text = candidate.get_text(" ").strip().lower()
        aria = (candidate.get("aria-label") or "").strip().lower()
        value = (candidate.get("value") or "").strip().lower()
        blob = f"{text} {aria} {value}"
        if any(phrase in blob for phrase in _DISMISS_VOCAB):
            return True
    return False


def _scroll_locked(soup) -> bool:
    for tag_name in ("body", "html"):
        tag = soup.find(tag_name)
        if tag is None:
            continue
        style = (tag.get("style") or "").lower()
        if _OVERFLOW_HIDDEN_RE.search(style):
            return True
        classes = " ".join(tag.get("class") or []).lower()
        if any(k in classes for k in _SCROLL_LOCK_CLASS_VOCAB):
            return True
    return False


class _Overlay:
    __slots__ = ("classes_id", "is_consent", "has_dismiss", "scroll_locked")

    def __init__(self, classes_id: str, is_consent: bool, has_dismiss: bool, scroll_locked: bool) -> None:
        self.classes_id = classes_id
        self.is_consent = is_consent
        self.has_dismiss = has_dismiss
        self.scroll_locked = scroll_locked


def _detect_overlay(page: ParsedPage) -> Optional[_Overlay]:
    if page.soup is None:
        return None
    for el in page.soup.find_all(True):
        style = (el.get("style") or "").lower()
        if not _POSITION_RE.search(style):
            continue
        blob = _classes_and_id(el)
        if not any(term in blob for term in _OVERLAY_VOCAB):
            continue
        return _Overlay(
            classes_id=blob,
            is_consent=any(term in blob for term in _CONSENT_VOCAB),
            has_dismiss=_has_dismiss_control(el),
            scroll_locked=_scroll_locked(page.soup),
        )
    return None


def check_interstitial_gate(
    crawl_result: CrawlResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    pages = list(crawl_result.pages.values())
    if not pages:
        return findings, counter

    consent_hits: list[tuple[ParsedPage, _Overlay]] = []
    other_hits: list[tuple[ParsedPage, _Overlay]] = []
    for page in pages:
        overlay = _detect_overlay(page)
        if overlay is None:
            continue
        (consent_hits if overlay.is_consent else other_hits).append((page, overlay))

    # -- non-consent interstitials: may recommend removal/deferral ---------
    if other_hits:
        blocking = [(p, o) for p, o in other_hits if o.scroll_locked and not o.has_dismiss]
        severity = "high" if blocking else "medium"
        sample_page, sample_overlay = (blocking or other_hits)[0]
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Content is gated behind a blocking interstitial before it renders",
            severity=severity,
            evidence=(
                f"{len(other_hits)}/{len(pages)} sampled pages ship a "
                f"full-viewport overlay in the DOM "
                f"(class/id={sample_overlay.classes_id!r}, position:fixed) "
                f"with {'no dismiss action reachable and scroll locked' if blocking else 'a dismiss control present but still rendered before content'}. "
                f"A visitor arriving from an assistant citation sees the "
                f"interstitial, not the answer the citation promised."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Remove this gate, or defer it until after the visitor "
                    "has seen the content (e.g. on exit-intent, scroll "
                    "depth, or a time delay)."
                ),
                priority=severity,
                details=(
                    "This is not a consent/legal notice - it is a growth "
                    "interstitial (email capture, app nag, or sign-up wall) "
                    "that has no regulatory reason to block first paint. "
                    "Move it behind an exit-intent trigger, a scroll-depth "
                    "threshold, or a delay of at least one page view."
                ),
                effort="quick-win",
            ),
            category="engagement",
            source_skill="engagement-audit",
            affected_urls=tuple(sorted({p.url for p, _ in other_hits}))[:10],
        ))
        counter += 1

    # -- consent/legal overlays: friction-minimization only, never removal --
    if consent_hits:
        undismissable = [(p, o) for p, o in consent_hits if not o.has_dismiss]
        severity = "medium" if undismissable else "low"
        sample_page, sample_overlay = (undismissable or consent_hits)[0]
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Consent/legal banner blocks content behind a full-viewport overlay",
            severity=severity,
            evidence=(
                f"{len(consent_hits)}/{len(pages)} sampled pages ship a "
                f"full-viewport overlay in the DOM "
                f"(class/id={sample_overlay.classes_id!r}, position:fixed) "
                f"matching consent/legal vocabulary (cookie/consent/gdpr/"
                f"age-verification). "
                + (
                    "No one-click accept/dismiss control is reachable in the "
                    "same HTML, so visitors cannot clear it."
                    if undismissable else
                    "A one-click accept/dismiss control is reachable in the "
                    "same HTML. This is a legally-motivated consent gate, "
                    "not a growth interstitial - narrowing it to a slim "
                    "non-blocking banner would reduce friction without "
                    "needing to remove it."
                )
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Add a reachable one-click accept/dismiss control - do "
                    "not remove the notice itself."
                    if undismissable else
                    "Minimize the banner's footprint and scroll-lock "
                    "duration - do not remove the notice itself."
                ),
                priority=severity,
                details=(
                    "This overlay serves a consent or legal-compliance "
                    "purpose and should stay. What can be reduced is "
                    "friction: shrink it from a full-viewport takeover to a "
                    "slim top/bottom banner, and release any "
                    "`overflow:hidden` scroll lock as soon as a choice is "
                    "recorded (or after a short grace period) so visitors "
                    "are not blocked from scrolling while deciding."
                ),
                effort="quick-win",
            ),
            category="engagement",
            source_skill="engagement-audit",
            affected_urls=tuple(sorted({p.url for p, _ in consent_hits}))[:10],
        ))
        counter += 1

    return findings, counter
