"""Sitemap discovery and parsing.

The sitemap is the cheapest thing in the whole audit. One request can return
hundreds of URLs *and* the ``lastmod`` values the freshness check needs anyway -
information that would otherwise cost hundreds of page fetches to approximate
badly. So discovery starts here and falls back to link crawling, not the reverse.

Sitemaps are attacker-controlled XML fetched from a site being audited, so two
defences apply before parsing: the response is already size-capped by the
fetcher, and any document declaring a DTD or entities is rejected outright.
``xml.etree`` does not resolve external entities, but it will happily expand
nested internal ones, which is enough to exhaust memory. An audit tool has no
legitimate reason to accept a sitemap with a DOCTYPE, so it simply does not.
"""

from __future__ import annotations

import gzip
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Iterable, Optional
from urllib.parse import urljoin
from xml.etree import ElementTree

from .budget import Budget
from .fetch import Fetcher, origin_of

__all__ = ["SitemapEntry", "SitemapResult", "discover_sitemap_urls", "fetch_sitemaps", "parse_sitemap"]

#: Conventional locations to try when robots.txt declares nothing.
_COMMON_PATHS = ("/sitemap.xml", "/sitemap_index.xml", "/sitemap-index.xml", "/sitemap1.xml")

_DOCTYPE_RE = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_NS_RE = re.compile(r"^\{[^}]+\}")

#: Depth limit for nested sitemap indexes. Real sites use one level; more than
#: two is either a mistake or a loop.
MAX_INDEX_DEPTH = 2


def _localname(tag: str) -> str:
    return _NS_RE.sub("", tag or "")


def _parse_lastmod(value: str) -> Optional[datetime]:
    """Parse the W3C datetime forms sitemaps actually use, permissively."""
    text = (value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    for candidate in (text, text.split("T")[0]):
        try:
            parsed = datetime.fromisoformat(candidate)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


@dataclass(frozen=True)
class SitemapEntry:
    """One ``<url>`` element."""

    loc: str
    lastmod: Optional[datetime] = None
    changefreq: str = ""
    priority: str = ""
    source: str = ""

    @property
    def age_days(self) -> Optional[float]:
        if self.lastmod is None:
            return None
        return (datetime.now(timezone.utc) - self.lastmod).total_seconds() / 86400.0


@dataclass
class SitemapResult:
    """Everything learned from a site's sitemaps, including what went wrong."""

    entries: list[SitemapEntry] = field(default_factory=list)
    sources_fetched: list[str] = field(default_factory=list)
    index_urls: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    truncated: bool = False

    @property
    def found(self) -> bool:
        return bool(self.sources_fetched)

    @property
    def urls(self) -> list[str]:
        return [e.loc for e in self.entries]

    @property
    def entries_with_lastmod(self) -> list[SitemapEntry]:
        return [e for e in self.entries if e.lastmod is not None]

    @property
    def lastmod_coverage(self) -> float:
        """Share of entries carrying a ``lastmod``. Low coverage is a freshness signal."""
        if not self.entries:
            return 0.0
        return len(self.entries_with_lastmod) / len(self.entries)

    def newest(self) -> Optional[datetime]:
        stamps = [e.lastmod for e in self.entries_with_lastmod]
        return max(stamps) if stamps else None

    def measurements(self) -> dict[str, object]:
        newest = self.newest()
        return {
            "sitemap_found": self.found,
            "sitemap_sources": list(self.sources_fetched),
            "entry_count": len(self.entries),
            "lastmod_coverage": round(self.lastmod_coverage, 3),
            "newest_lastmod": newest.isoformat() if newest else None,
            "index_count": len(self.index_urls),
            "errors": list(self.errors),
            "truncated": self.truncated,
        }


def parse_sitemap(content: bytes, source: str = "") -> tuple[list[SitemapEntry], list[str], list[str]]:
    """Parse one sitemap document.

    Returns ``(entries, nested_sitemap_urls, errors)``. A sitemap index yields
    nested URLs and no entries; a URL set yields the reverse.
    """
    errors: list[str] = []

    if content[:2] == b"\x1f\x8b":            # gzip magic; .xml.gz is common
        try:
            content = gzip.decompress(content)
        except OSError as exc:
            return [], [], [f"{source}: gzip decompression failed ({exc})"]

    if _DOCTYPE_RE.search(content[:4096]):
        # Refused rather than parsed. A sitemap has no legitimate need for a DTD,
        # and entity expansion on attacker-controlled XML is a denial-of-service
        # vector against our own five-minute budget.
        return [], [], [f"{source}: refused - sitemap declares a DOCTYPE or entities"]

    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError as exc:
        return [], [], [f"{source}: malformed XML ({exc})"]

    entries: list[SitemapEntry] = []
    nested: list[str] = []
    root_name = _localname(root.tag).lower()

    if root_name == "sitemapindex":
        for node in root:
            if _localname(node.tag).lower() != "sitemap":
                continue
            loc = next((c.text for c in node if _localname(c.tag).lower() == "loc"), None)
            if loc and loc.strip():
                nested.append(loc.strip())
        return entries, nested, errors

    if root_name != "urlset":
        errors.append(f"{source}: unexpected root element <{root_name}>")

    for node in root:
        if _localname(node.tag).lower() != "url":
            continue
        fields: dict[str, str] = {}
        for child in node:
            fields[_localname(child.tag).lower()] = (child.text or "").strip()
        loc = fields.get("loc", "")
        if not loc:
            continue
        entries.append(
            SitemapEntry(
                loc=loc,
                lastmod=_parse_lastmod(fields.get("lastmod", "")),
                changefreq=fields.get("changefreq", ""),
                priority=fields.get("priority", ""),
                source=source,
            )
        )
    return entries, nested, errors


def discover_sitemap_urls(fetcher: Fetcher, site_url: str) -> list[str]:
    """Candidate sitemap URLs: robots.txt declarations first, then conventions.

    robots.txt is authoritative and free - the file has already been fetched to
    answer the crawl-permission question, so its ``Sitemap:`` lines cost nothing.
    """
    origin = origin_of(site_url)
    declared = list(fetcher.declared_sitemaps(site_url))
    candidates = [urljoin(origin + "/", url) for url in declared]
    for path in _COMMON_PATHS:
        candidate = origin + path
        if candidate not in candidates:
            candidates.append(candidate)
    return candidates


def fetch_sitemaps(
    fetcher: Fetcher,
    site_url: str,
    *,
    budget: Optional[Budget] = None,
    max_entries: int = 3000,
    max_documents: int = 8,
    candidates: Optional[Iterable[str]] = None,
) -> SitemapResult:
    """Fetch and flatten a site's sitemaps, following indexes one or two levels.

    Stops at the first conventional location that works: once a real sitemap is
    found, probing the remaining guesses would spend requests to learn nothing.
    """
    budget = budget or fetcher.budget
    result = SitemapResult()
    queue: list[tuple[str, int]] = [
        (url, 0) for url in (candidates if candidates is not None else discover_sitemap_urls(fetcher, site_url))
    ]
    seen: set[str] = set()
    documents = 0
    found_any = False

    while queue:
        url, depth = queue.pop(0)
        if url in seen or documents >= max_documents or budget.out_of_time:
            continue
        seen.add(url)

        # Conventional guesses are probes: once one has produced a real sitemap,
        # the rest are not worth a request. Nested index children are not probes,
        # so they keep going.
        if found_any and depth == 0 and url not in set(fetcher.declared_sitemaps(site_url)):
            continue

        response = fetcher.get_bytes(url)
        documents += 1
        if response is None:
            continue
        if not response.ok:
            if response.status and response.status != 404:
                result.errors.append(f"{url}: HTTP {response.status}")
            continue

        entries, nested, errors = parse_sitemap(response.content, source=url)
        result.errors.extend(errors)
        if entries or nested:
            found_any = True
            result.sources_fetched.append(url)
        if nested:
            result.index_urls.append(url)
            if depth < MAX_INDEX_DEPTH:
                queue.extend((child, depth + 1) for child in nested if child not in seen)

        for entry in entries:
            if len(result.entries) >= max_entries:
                result.truncated = True
                break
            result.entries.append(entry)
        if result.truncated:
            break

    return result
