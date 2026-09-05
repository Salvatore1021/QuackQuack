"""HTML parsing: turn a fetched page into the measurements the checks reason over.

The important product of this module is not the DOM - it is the **contrast
between what a machine can read and what the markup weighs**. A page that looks
complete to a person can be almost empty to a text extractor, and the numbers
computed here (visible text length, text-to-code ratio, empty root containers,
``<noscript>`` size) are what make that difference measurable rather than a
matter of opinion.

Nothing here executes JavaScript. That is the point: this module sees what a
simple crawler sees, which is the same view the discovery funnel gets.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

__all__ = ["Link", "ParsedPage", "parse", "visible_text_of"]

#: Elements whose text a reader never sees, and which a text extractor should
#: not count as content. ``<noscript>`` is excluded here but measured separately -
#: a large noscript block is itself a render-gap signal.
_NON_CONTENT_TAGS = ("script", "style", "template", "svg", "canvas", "noscript", "iframe")

#: Container ids and attributes used by the common single-page-app frameworks.
#: An empty one of these is the classic "server sent a shell, JS fills it in" shape.
_SPA_ROOT_SELECTORS = (
    "#root", "#app", "#__next", "#__nuxt", "#___gatsby", "#svelte",
    "[data-reactroot]", "[ng-version]", "[data-server-rendered]",
)

_WS_RE = re.compile(r"\s+")
_SENTENCE_RE = re.compile(r"[.!?]+(?:\s|$)")


def _collapse(text: str) -> str:
    return _WS_RE.sub(" ", text or "").strip()


@dataclass(frozen=True)
class Link:
    """One anchor, resolved against the page it was found on."""

    href: str
    text: str
    rel: tuple[str, ...] = ()
    internal: bool = False
    nofollow: bool = False

    @property
    def is_empty_anchor(self) -> bool:
        """Anchor with no text - invisible to a reader following the link graph."""
        return not self.text.strip()


@dataclass
class ParsedPage:
    """Everything the checks need from one page, plus the soup for lane-specific work."""

    url: str
    status: int = 200

    # Head-level signals
    title: str = ""
    meta_description: str = ""
    meta_robots: str = ""
    canonical: str = ""
    lang: str = ""

    # HTTP response headers worth reasoning over. Set by the crawler from the
    # FetchResult, not by parse() itself - parse() sees only the body.
    last_modified: str = ""

    # Body content
    visible_text: str = ""
    headings: tuple[tuple[int, str], ...] = ()
    links: tuple[Link, ...] = ()

    # Render-gap measurements
    raw_bytes: int = 0
    text_chars: int = 0
    script_count: int = 0
    external_script_count: int = 0
    inline_script_chars: int = 0
    noscript_chars: int = 0
    empty_spa_roots: tuple[str, ...] = ()
    populated_spa_roots: tuple[str, ...] = ()

    # Structure
    image_count: int = 0
    images_missing_alt: int = 0
    form_count: int = 0
    word_count: int = 0
    sentence_count: int = 0

    soup: Optional[BeautifulSoup] = field(default=None, repr=False, compare=False)

    # -- derived measurements ----------------------------------------------

    @property
    def text_to_code_ratio(self) -> float:
        """Visible characters per byte of markup.

        The single most useful render-gap number: a server-rendered article sits
        well above a JS shell, which spends its bytes on script tags and markup
        scaffolding with almost no readable text between them. The threshold that
        separates them is **measured in Step 3**, not asserted here - this module
        reports the number and takes no position on what it means.
        """
        if self.raw_bytes <= 0:
            return 0.0
        return self.text_chars / self.raw_bytes

    @property
    def has_empty_spa_root(self) -> bool:
        return bool(self.empty_spa_roots)

    @property
    def internal_links(self) -> tuple[Link, ...]:
        return tuple(link for link in self.links if link.internal)

    @property
    def external_links(self) -> tuple[Link, ...]:
        return tuple(link for link in self.links if not link.internal)

    def heading_texts(self, level: Optional[int] = None) -> tuple[str, ...]:
        return tuple(t for lvl, t in self.headings if level is None or lvl == level)

    def contains_text(self, needle: str) -> bool:
        """Case-insensitive search of the **visible** text only.

        Deliberately not a search of the raw HTML: the question these checks ask
        is whether a fact is readable, and a string buried in a script tag or an
        attribute is not.
        """
        return needle.casefold() in self.visible_text.casefold()

    def measurements(self) -> dict[str, object]:
        """Flat numeric view, for the Step 3 calibration corpus."""
        return {
            "url": self.url,
            "status": self.status,
            "raw_bytes": self.raw_bytes,
            "text_chars": self.text_chars,
            "text_to_code_ratio": round(self.text_to_code_ratio, 5),
            "word_count": self.word_count,
            "sentence_count": self.sentence_count,
            "script_count": self.script_count,
            "external_script_count": self.external_script_count,
            "inline_script_chars": self.inline_script_chars,
            "noscript_chars": self.noscript_chars,
            "empty_spa_roots": list(self.empty_spa_roots),
            "populated_spa_roots": list(self.populated_spa_roots),
            "internal_link_count": len(self.internal_links),
            "external_link_count": len(self.external_links),
            "heading_count": len(self.headings),
            "image_count": self.image_count,
            "images_missing_alt": self.images_missing_alt,
            "has_title": bool(self.title),
            "has_meta_description": bool(self.meta_description),
            "has_canonical": bool(self.canonical),
        }


def visible_text_of(soup: BeautifulSoup) -> str:
    """Text a reader would see, with non-content elements removed."""
    clone = BeautifulSoup(str(soup), "html.parser")
    for tag in clone(_NON_CONTENT_TAGS):
        tag.decompose()
    return _collapse(clone.get_text(" "))


def parse(html: str, url: str, *, status: int = 200) -> ParsedPage:
    """Parse one page. Never raises on malformed markup - broken HTML is a finding."""
    soup = BeautifulSoup(html or "", "html.parser")
    page = ParsedPage(url=url, status=status, soup=soup)

    page.raw_bytes = len((html or "").encode("utf-8", errors="ignore"))

    # -- head signals ------------------------------------------------------
    if soup.title and soup.title.string:
        page.title = _collapse(soup.title.string)

    for meta in soup.find_all("meta"):
        name = (meta.get("name") or "").lower()
        content = meta.get("content") or ""
        if name == "description":
            page.meta_description = _collapse(content)
        elif name == "robots":
            page.meta_robots = _collapse(content).lower()

    canonical = soup.find("link", rel=lambda v: v and "canonical" in [r.lower() for r in (v if isinstance(v, list) else [v])])
    if canonical and canonical.get("href"):
        page.canonical = urljoin(url, canonical["href"].strip())

    html_tag = soup.find("html")
    if html_tag and html_tag.get("lang"):
        page.lang = _collapse(html_tag["lang"])

    # -- render-gap measurements -------------------------------------------
    scripts = soup.find_all("script")
    page.script_count = len(scripts)
    page.external_script_count = sum(1 for s in scripts if s.get("src"))
    page.inline_script_chars = sum(len(s.string or "") for s in scripts if not s.get("src"))
    page.noscript_chars = sum(len(_collapse(n.get_text(" "))) for n in soup.find_all("noscript"))

    empty_roots: list[str] = []
    populated_roots: list[str] = []
    for selector in _SPA_ROOT_SELECTORS:
        try:
            matches = soup.select(selector)
        except Exception:      # malformed selector support varies by parser build
            continue
        for node in matches:
            # A root is "empty" if it holds essentially no readable text. Some
            # frameworks leave a loading spinner or a few characters behind, so
            # this is a threshold rather than a strict emptiness test.
            if len(_collapse(node.get_text(" "))) < 40:
                empty_roots.append(selector)
            else:
                populated_roots.append(selector)
            break
    page.empty_spa_roots = tuple(dict.fromkeys(empty_roots))
    page.populated_spa_roots = tuple(dict.fromkeys(populated_roots))

    # -- content -----------------------------------------------------------
    page.visible_text = visible_text_of(soup)
    page.text_chars = len(page.visible_text)
    page.word_count = len(page.visible_text.split()) if page.visible_text else 0
    page.sentence_count = len(_SENTENCE_RE.findall(page.visible_text))

    page.headings = tuple(
        (int(tag.name[1]), _collapse(tag.get_text(" ")))
        for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])
        if _collapse(tag.get_text(" "))
    )

    images = soup.find_all("img")
    page.image_count = len(images)
    page.images_missing_alt = sum(1 for img in images if not (img.get("alt") or "").strip())
    page.form_count = len(soup.find_all("form"))

    # -- links -------------------------------------------------------------
    base_host = urlparse(url).netloc.lower()
    links: list[Link] = []
    for anchor in soup.find_all("a"):
        href = (anchor.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:", "data:")):
            continue
        resolved = urljoin(url, href)
        scheme = urlparse(resolved).scheme
        if scheme not in ("http", "https"):
            continue
        rel_attr = anchor.get("rel") or []
        rel = tuple(r.lower() for r in (rel_attr if isinstance(rel_attr, list) else [rel_attr]))
        links.append(
            Link(
                href=resolved,
                text=_collapse(anchor.get_text(" ")),
                rel=rel,
                internal=urlparse(resolved).netloc.lower() == base_host,
                nofollow="nofollow" in rel,
            )
        )
    page.links = tuple(links)

    return page
