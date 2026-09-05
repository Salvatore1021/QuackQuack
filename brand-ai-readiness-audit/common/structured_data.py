"""Structured-data extraction: JSON-LD, microdata, OpenGraph, Twitter cards.

This module **extracts and reports**; it does not judge. Deciding that a missing
``Product`` type is a high-severity finding is the job of
``crawl-render-audit/checks/structured_data.py``, which has the site context to
know whether product pages were expected. Keeping the two apart is what lets the
same extraction feed a freshness check and an engagement check without either
inheriting the other's opinions.

One extraction decision matters more than the rest: **malformed JSON-LD is
captured, not swallowed**. A block that fails to parse is discarded wholesale by
the consumers it was written for, so a page carrying broken markup is often
worse off than one carrying none - it looks instrumented and behaves as if it
is not. Silently skipping the block would hide exactly that.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

from bs4 import BeautifulSoup

__all__ = ["JsonLdBlock", "StructuredData", "extract"]

_WS_RE = re.compile(r"\s+")

#: Schema.org types that carry the facts assistants most often need to quote.
#: Used only for convenience lookups - absence of one is not itself a verdict.
COMMERCIALLY_IMPORTANT_TYPES = (
    "Product", "Offer", "AggregateOffer", "Organization", "LocalBusiness",
    "Article", "NewsArticle", "BlogPosting", "FAQPage", "BreadcrumbList",
    "Person", "Event", "Recipe", "Review", "AggregateRating", "WebSite",
)


def _collapse(text: str) -> str:
    return _WS_RE.sub(" ", text or "").strip()


def _types_in(node: Any) -> list[str]:
    """Every ``@type`` anywhere in a JSON-LD document, including nested nodes.

    Types are routinely buried - an ``Offer`` inside a ``Product``, a ``Product``
    inside an ``ItemList``, everything inside an ``@graph``. Walking the whole
    structure is the only reliable way to answer "does this page declare an
    Offer at all".
    """
    found: list[str] = []
    if isinstance(node, dict):
        raw = node.get("@type")
        if isinstance(raw, str):
            found.append(raw)
        elif isinstance(raw, list):
            found.extend(t for t in raw if isinstance(t, str))
        for value in node.values():
            found.extend(_types_in(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_types_in(item))
    return found


def _strip_schema_prefix(type_name: str) -> str:
    return type_name.rsplit("/", 1)[-1].rsplit(":", 1)[-1]


@dataclass(frozen=True)
class JsonLdBlock:
    """One ``<script type="application/ld+json">`` element."""

    raw: str
    data: Optional[Any] = None
    error: Optional[str] = None
    types: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        return self.error is None and self.data is not None


@dataclass
class StructuredData:
    """Everything machine-readable a page declares about itself."""

    jsonld: tuple[JsonLdBlock, ...] = ()
    microdata_types: tuple[str, ...] = ()
    opengraph: dict[str, str] = field(default_factory=dict)
    twitter: dict[str, str] = field(default_factory=dict)

    # -- JSON-LD views ------------------------------------------------------

    @property
    def valid_blocks(self) -> tuple[JsonLdBlock, ...]:
        return tuple(b for b in self.jsonld if b.valid)

    @property
    def invalid_blocks(self) -> tuple[JsonLdBlock, ...]:
        """Blocks a consumer would discard. Present-but-broken is its own failure."""
        return tuple(b for b in self.jsonld if not b.valid)

    @property
    def types(self) -> tuple[str, ...]:
        """Distinct schema.org types declared in valid JSON-LD, sorted."""
        seen: set[str] = set()
        for block in self.valid_blocks:
            seen.update(_strip_schema_prefix(t) for t in block.types)
        return tuple(sorted(seen))

    @property
    def all_types(self) -> tuple[str, ...]:
        """JSON-LD types plus microdata types."""
        return tuple(sorted(set(self.types) | set(self.microdata_types)))

    def has_type(self, *names: str) -> bool:
        available = {t.casefold() for t in self.all_types}
        return any(name.casefold() in available for name in names)

    def nodes_of_type(self, name: str) -> list[dict[str, Any]]:
        """Every JSON-LD node declaring the given type, at any nesting depth."""
        target = name.casefold()
        found: list[dict[str, Any]] = []

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                raw = node.get("@type")
                declared = [raw] if isinstance(raw, str) else (raw or [])
                if any(
                    isinstance(t, str) and _strip_schema_prefix(t).casefold() == target
                    for t in declared
                ):
                    found.append(node)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        for block in self.valid_blocks:
            walk(block.data)
        return found

    # -- summary ------------------------------------------------------------

    @property
    def is_empty(self) -> bool:
        """No machine-readable description of the page at all."""
        return not self.jsonld and not self.microdata_types and not self.opengraph

    def measurements(self) -> dict[str, object]:
        """Flat view for the Step 3 calibration corpus."""
        return {
            "jsonld_block_count": len(self.jsonld),
            "jsonld_invalid_count": len(self.invalid_blocks),
            "jsonld_types": list(self.types),
            "microdata_types": list(self.microdata_types),
            "opengraph_keys": sorted(self.opengraph),
            "has_og_description": "description" in self.opengraph,
            "twitter_keys": sorted(self.twitter),
            "is_empty": self.is_empty,
        }


def extract(source: "BeautifulSoup | str") -> StructuredData:
    """Pull every structured-data representation out of a page."""
    soup = source if isinstance(source, BeautifulSoup) else BeautifulSoup(source or "", "html.parser")
    data = StructuredData()

    # -- JSON-LD -----------------------------------------------------------
    blocks: list[JsonLdBlock] = []
    for script in soup.find_all("script"):
        script_type = (script.get("type") or "").strip().lower()
        if script_type != "application/ld+json":
            continue
        raw = script.string or script.get_text() or ""
        raw = raw.strip()
        if not raw:
            blocks.append(JsonLdBlock(raw="", error="empty ld+json block"))
            continue
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, ValueError) as exc:
            # Kept, with the reason. A consumer discards this block entirely, so
            # the page is instrumented in appearance only - a real finding.
            blocks.append(JsonLdBlock(raw=raw[:2000], error=f"invalid JSON: {exc}"))
            continue
        blocks.append(
            JsonLdBlock(
                raw=raw[:2000],
                data=parsed,
                types=tuple(_strip_schema_prefix(t) for t in _types_in(parsed)),
            )
        )
    data.jsonld = tuple(blocks)

    # -- microdata ---------------------------------------------------------
    microdata: list[str] = []
    for node in soup.find_all(attrs={"itemtype": True}):
        itemtype = node.get("itemtype")
        values = itemtype if isinstance(itemtype, list) else [itemtype]
        for value in values:
            for token in str(value).split():
                if token.strip():
                    microdata.append(_strip_schema_prefix(token.strip()))
    data.microdata_types = tuple(sorted(set(microdata)))

    # -- OpenGraph and Twitter cards ---------------------------------------
    og: dict[str, str] = {}
    tw: dict[str, str] = {}
    for meta in soup.find_all("meta"):
        prop = (meta.get("property") or meta.get("name") or "").strip().lower()
        content = _collapse(meta.get("content") or "")
        if not prop or not content:
            continue
        if prop.startswith("og:"):
            og.setdefault(prop[3:], content)
        elif prop.startswith("twitter:"):
            tw.setdefault(prop[8:], content)
    data.opengraph = og
    data.twitter = tw

    return data
