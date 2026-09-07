"""Fact-explicitness detector: are the facts an assistant would quote stated
in visible page text, or only in machine markup and images?

A fact declared in JSON-LD but absent from the visible body is a **phantom
fact**. Most assistants trust visible text more than markup when the two
disagree, and a fact locked in an image or PDF is invisible to every current
crawler that does not run OCR. Both patterns make an assistant more likely to
answer from a stale training snapshot than from the page it just fetched.

Two failure modes checked here:

* **Phantom facts** - JSON-LD Product/Offer nodes declare a price or a
  telephone/streetAddress in an Organization block, but the string never
  appears in the visible text. Medium.
* **Facts-in-images** - a page is heavy on images and light on text, so
  whatever it is trying to communicate is likely trapped in pixels. Medium.
"""
from __future__ import annotations

import re
from typing import Any

from common.link_crawler import CrawlResult
from common.parse_html import ParsedPage
from common.schema import Finding, Report, SuggestedAction
from common.structured_data import extract as extract_structured_data

__all__ = ["check_fact_explicitness"]

_PRICE_CHARS_RE = re.compile(r"[^\d.,]")


def _price_variants(raw: Any) -> tuple[str, ...]:
    """Return the visible-text forms of a JSON-LD price value worth searching for.

    JSON-LD prices are often numeric ("1299", "1299.00") while visible text
    formats them ("1,299", "1299.00", "1.299"). Compare on the digits alone
    plus a few common formatted forms.
    """
    if raw is None:
        return ()
    text = str(raw).strip()
    if not text:
        return ()
    digits = _PRICE_CHARS_RE.sub("", text)
    if not any(ch.isdigit() for ch in digits):
        return ()
    variants = {text, digits}
    if "." in digits and digits.split(".")[-1] == "00":
        variants.add(digits.split(".")[0])
    return tuple(v for v in variants if v)


def _phantom_facts_for(page: ParsedPage) -> list[str]:
    """Every JSON-LD fact on this page that never appears in its visible text."""
    if page.soup is None:
        return []
    sd = extract_structured_data(page.soup)
    if not sd.valid_blocks:
        return []
    phantoms: list[str] = []

    for offer in sd.nodes_of_type("Offer"):
        price = offer.get("price") or offer.get("lowPrice")
        for variant in _price_variants(price):
            if not page.contains_text(variant):
                phantoms.append(f"Offer.price={price!r}")
                break

    for product in sd.nodes_of_type("Product"):
        offers = product.get("offers") or {}
        candidates = offers if isinstance(offers, list) else [offers]
        for offer in candidates:
            if not isinstance(offer, dict):
                continue
            price = offer.get("price") or offer.get("lowPrice")
            for variant in _price_variants(price):
                if not page.contains_text(variant):
                    phantoms.append(f"Product.offers.price={price!r}")
                    break

    for entity_type in ("Organization", "LocalBusiness", "Restaurant", "Store"):
        for entity in sd.nodes_of_type(entity_type):
            phone = entity.get("telephone")
            if isinstance(phone, str) and phone.strip():
                digits = re.sub(r"\D", "", phone)
                if digits and digits not in re.sub(r"\D", "", page.visible_text):
                    phantoms.append(f"{entity_type}.telephone={phone!r}")

    return phantoms


def check_fact_explicitness(
    crawl_result: CrawlResult,
    counter_start: int = 1,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start

    if not crawl_result.pages:
        return findings, counter

    # -- Phantom facts ---------------------------------------------------------
    pages_with_phantoms: dict[str, list[str]] = {}
    for url, page in crawl_result.pages.items():
        phantoms = _phantom_facts_for(page)
        if phantoms:
            pages_with_phantoms[url] = phantoms

    if pages_with_phantoms:
        sample_url = sorted(pages_with_phantoms)[0]
        sample_facts = ", ".join(pages_with_phantoms[sample_url][:2])
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Facts appear in JSON-LD but not in visible page text",
            severity="medium",
            evidence=(
                f"{len(pages_with_phantoms)}/{len(crawl_result.pages)} fetched "
                f"pages declare facts in JSON-LD that never appear in the visible "
                f"body text. Example ({sample_url}): {sample_facts}. Assistants "
                f"often trust visible copy over markup when they disagree."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "State prices, phone numbers, and addresses in the page's "
                    "visible copy, not only in JSON-LD."
                ),
                priority="medium",
                details=(
                    "The template usually generates JSON-LD from the same data "
                    "that renders the visible copy; audit for cases where price "
                    "renders through a client-side JS component (e.g. Shopify "
                    "money-format helpers) after hydration but is baked into "
                    "the JSON-LD server-side. Emit the price in server-rendered "
                    "HTML too - assistants weight visible text over markup."
                ),
                effort="template-change",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=tuple(sorted(pages_with_phantoms))[:10],
        ))
        counter += 1

    # -- Facts in images -------------------------------------------------------
    image_heavy_pages = sorted(
        (p for p in crawl_result.pages.values() if p.image_count >= 5 and p.word_count < 200),
        key=lambda p: p.url,
    )
    image_heavy = [p.url for p in image_heavy_pages]
    if image_heavy_pages:
        sample = ", ".join(
            f"{p.url} ({p.image_count} images/{p.word_count}w)" for p in image_heavy_pages[:3]
        )
        findings.append(Finding(
            id=Report.finding_id(counter),
            title="Image-heavy pages carry little readable text",
            severity="medium",
            evidence=(
                f"{len(image_heavy)}/{len(crawl_result.pages)} fetched pages "
                f"have 5+ images and fewer than 200 visible words. Examples: "
                f"{sample}. Any fact communicated in those images is invisible "
                f"to a crawler that does not run OCR."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Move key facts (offers, hours, contact) out of image assets "
                    "and into HTML body text. Keep the image alt attributes "
                    "descriptive as a fallback."
                ),
                priority="medium",
                details=(
                    "Menu images, opening-hours graphics, price-list PNGs, "
                    "screenshot-of-a-price-table - all should be paralleled by "
                    "readable HTML. If the design requires the image, add the "
                    "same facts to alt text and to a visually-hidden text block."
                ),
                effort="template-change",
            ),
            category="discoverability",
            source_skill="crawl-render-audit",
            affected_urls=tuple(image_heavy[:10]),
        ))
        counter += 1

    return findings, counter
