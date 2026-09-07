"""Next-steps detector: does a page tell the visitor what to do next?

A dead-end page has no onward links; a next-steps failure is the reverse -
the links exist, but none of them communicate an action. A page full of
"Read more" and "Home" links has orientation but no momentum.

Detected by scanning visible anchor text for action-oriented phrases. If a
whole template lacks any such phrase across every sampled page, arriving
visitors have to guess what to do.

One failure mode:

* **Templates with no action-oriented links** - medium.

The vocabulary is deliberately broad (buy/shop/order/book/contact/subscribe/
get started/sign up/learn more/download/etc). A page that trips this check
really is offering the visitor nothing to do.
"""
from __future__ import annotations

from common.link_crawler import CrawlResult
from common.schema import Finding, Report, SuggestedAction

__all__ = ["check_next_steps", "CTA_PHRASES"]

#: Case-folded action phrases. If any anchor text on a page contains any of
#: these, that page has a next step for the visitor.
CTA_PHRASES: tuple[str, ...] = (
    "buy", "shop", "add to cart", "add to bag", "checkout",
    "book", "reserve", "order", "order now",
    "contact", "email us", "call us", "get in touch",
    "subscribe", "sign up", "sign in", "log in", "register",
    "get started", "start free", "start trial", "try free",
    "download", "get the app", "install",
    "learn more", "read more", "see plans", "see pricing", "view pricing",
    "request demo", "book demo", "request a quote",
)

_MIN_TEMPLATE_SAMPLE = 2


def _page_has_cta(page) -> bool:
    for link in page.links:
        text = link.text.casefold()
        if any(phrase in text for phrase in CTA_PHRASES):
            return True
    return False


def check_next_steps(
    crawl_result: CrawlResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    if not crawl_result.pages:
        return findings, counter

    by_template = crawl_result.fetched_by_template()
    for template, pages in by_template.items():
        if len(pages) < _MIN_TEMPLATE_SAMPLE:
            continue
        without_cta = sorted(p.url for p in pages if not _page_has_cta(p))
        if len(without_cta) < len(pages):
            continue    # at least one page in the template has a CTA
        sample = ", ".join(without_cta[:3])
        findings.append(Finding(
            id=Report.finding_id(counter),
            title=f"Template {template} offers no action-oriented link",
            severity="medium",
            evidence=(
                f"{len(pages)}/{len(pages)} sampled pages on template "
                f"{template!r} carry no anchor text matching action phrases "
                f"(buy, shop, book, subscribe, get started, etc). Examples: "
                f"{sample}. Visitors landing here have onward links but "
                f"nothing that reads as a next step."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Add a primary call-to-action in the visible copy of every "
                    "page in this template - something a reader would click on "
                    "specifically to make progress."
                ),
                priority="medium",
                details=(
                    "The CTA text matters as much as its presence - vague 'Learn "
                    "more' underperforms a specific 'Book a demo', 'See pricing', "
                    "'Add to cart', 'Order online'. Match the phrasing to the "
                    "action the visitor arriving from an assistant would want next."
                ),
                effort="template-change",
            ),
            category="engagement",
            source_skill="engagement-audit",
            affected_urls=tuple(without_cta[:10]),
        ))
        counter += 1

    return findings, counter
