"""The bounded sampler.

Not a general-purpose crawler. Its job is to produce **defensible ratios** -
"0/12 product pages carry JSON-LD" - inside a fixed time budget, on sites whose
size is unknown in advance. Three ideas do that work:

**Sitemap for inventory, crawl for structure.** A sitemap answers "what pages
exist" in one request. It cannot answer "how many clicks from the homepage is
this", which the engagement checks need. So the two are combined: sitemap URLs
widen the universe, a breadth-first walk measures depth.

**Breadth-first, never depth-first.** If the budget runs out mid-crawl - and on
a large site it will - BFS leaves us holding the shallow, commercially important
pages. DFS would leave us deep in one branch having never seen the pricing page.

**Templates derived from the corpus, not guessed per URL.** Whether ``/p/x9`` is
a product page cannot be told from that URL alone. But across a few hundred URLs
the shape is obvious: a path position whose parent has many distinct children is
an identifier, not a section. That is measured here rather than pattern-matched,
which is why it works on sites whose URL conventions nobody has seen before.

Sampling within a template is evenly spaced over the sorted list, so the same
site yields the same sample on every run - a report that changed its evidence
between identical runs would be worthless.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Iterable, Optional
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

from .budget import Budget
from .fetch import Fetcher, looks_like_page, origin_of
from .parse_html import ParsedPage, parse

__all__ = [
    "same_site",
    "normalize_url",
    "derive_templates",
    "sample_evenly",
    "CrawlResult",
    "Crawler",
]

#: Query parameters that identify a campaign or a session rather than a page.
#: Left in, they turn one page into dozens of "distinct" URLs and every ratio
#: computed from the sample becomes wrong.
_TRACKING_PARAMS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "utm_id",
    "gclid", "gclsrc", "dclid", "fbclid", "msclkid", "twclid", "igshid", "ttclid",
    "mc_cid", "mc_eid", "_ga", "_gl", "yclid", "wickedid", "ref_src", "ref_url",
    "s_kwcid", "vero_id", "hsa_acc", "hsa_cam", "hsa_grp", "hsa_ad",
})

#: A path position whose parent has at least this many distinct children is
#: treated as an identifier slot rather than a named section.
DEFAULT_COLLAPSE_THRESHOLD = 5

#: The first path segment is held to a far higher bar. Top-level segments are
#: almost always named sections - ``/about``, ``/blog``, ``/shop``, ``/help`` -
#: and a site with five of them would otherwise collapse its entire first level
#: to ``/*``, destroying every template distinction below it. Only a site that
#: really does put hundreds of items at the root clears this.
ROOT_COLLAPSE_THRESHOLD = 25

#: Below the count threshold, a sibling group still collapses if the segments
#: themselves look like identifiers rather than words.
_IDENTIFIER_RATIO = 0.8
_MIN_SIBLINGS_TO_COLLAPSE = 3


def _identifier_like(segment: str) -> bool:
    """Whether a path segment reads as a generated id rather than a section name.

    ``velocity-x9-mens-running-shoe`` and ``2024`` and ``sku-88213`` are
    identifiers; ``about``, ``blog``, ``running`` are names. Counting siblings
    alone cannot tell them apart on a site with only three products, so shape is
    consulted too.
    """
    return (
        any(ch.isdigit() for ch in segment)
        or len(segment) >= 12
        or segment.count("-") >= 2
    )


def _should_collapse(children: Iterable[str], depth: int, threshold: int, root_threshold: int) -> bool:
    names = list(children)
    count = len(names)
    if count < _MIN_SIBLINGS_TO_COLLAPSE:
        return False
    if depth == 0 and count < root_threshold:
        return False
    if count >= threshold:
        return True
    identifiers = sum(1 for name in names if _identifier_like(name))
    return identifiers / count >= _IDENTIFIER_RATIO


#: How many internal links a single page may contribute to the breadth-first
#: frontier.
#:
#: **Derived, not tuned.** The value follows from what the walk is *for*. Its
#: job is to measure click-depth from the homepage, and an instrument cannot
#: measure a threshold it never reaches: `navigation_depth` scores a template as
#: too deep at **3 clicks** - the long-standing three-click heuristic, chosen
#: independently of this crawler - so the walk has to be able to reach depth 3
#: inside the navigation half of the page budget.
#:
#: Breadth-first with fan-out ``f`` visits ``1 + f + f^2 + ...`` pages by depth.
#: With the default ``nav_cap`` of 10, ``f = 2`` gives 1 + 2 + 4 + 3 across
#: depths 0-3; ``f = 3`` exhausts the cap at depth 2 and makes the threshold
#: unmeasurable. Two is therefore the largest fan-out that can observe the
#: phenomenon the check defines.
#:
#: An earlier version of this constant was picked simply because it made a check
#: fire, which is the wrong direction of reasoning - the measurement should
#: follow from the question, not the question from the measurement. It is
#: recorded here because the value is the same either way and the justification
#: is not.
#:
#: Without any cap the walk never descends at all: a homepage links to 100+
#: pages, the queue fills with depth-1 URLs, and the cap is spent before one
#: depth-2 URL is dequeued. Measured across every audited site, the depth
#: distribution was always {-1, 0, 1}, leaving `navigation_depth` and
#: `visible_wayfinding` unable to fire in 47 consecutive reports.
#:
#: Template breadth is not lost: that is ``_fill_templates``' job, driven by the
#: sitemap rather than by the link walk.
def _frontier_fan_out(nav_cap: int) -> int:
    """Largest fan-out that still reaches depth 3 within ``nav_cap`` pages."""
    for fan_out in range(4, 1, -1):
        reach, budget, width = 0, nav_cap, 1
        while budget > 0 and reach < 4:
            take = min(width, budget)
            if take <= 0:
                break
            budget -= take
            reach += 1
            width *= fan_out
        if reach >= 4:          # depths 0,1,2,3 all reached
            return fan_out
    return 2


#: Kept as a module constant for the default budget so the value is greppable
#: and testable; ``crawl()`` recomputes it from the actual ``nav_cap``.
_MAX_FRONTIER_LINKS_PER_PAGE = _frontier_fan_out(10)


def same_site(a: str, b: str) -> bool:
    """Whether two URLs belong to the same site, ignoring a leading ``www.``.

    ``origin_of`` compares host strings exactly, which silently splits a site in
    two whenever the apex redirects to ``www`` (or the reverse) - an extremely
    common configuration. Observed on khoj.city: the seed ``https://khoj.city``
    301s to ``https://www.khoj.city``, its sitemap declares 1,050 ``www`` URLs,
    and an exact-origin filter discarded **every one of them** plus every
    internal link, leaving a 6-page audit of a 1,050-page site that reported no
    coverage limitation at all.
    """
    def key(url: str) -> str:
        origin = origin_of(url)
        scheme, _, host = origin.partition("://")
        return scheme + "://" + host.removeprefix("www.")
    return key(a) == key(b)


def normalize_url(url: str, base: Optional[str] = None) -> str:
    """Canonical form for deduplication.

    Trailing slashes are stripped (except at the root). Two URLs differing only
    by a trailing slash are almost always one page, and counting it twice is the
    quiet way a "12 product pages" sample becomes a lie.
    """
    if base:
        url = urljoin(base, url)
    parts = urlparse(url.strip())

    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    if (scheme == "http" and netloc.endswith(":80")) or (scheme == "https" and netloc.endswith(":443")):
        netloc = netloc.rsplit(":", 1)[0]

    path = parts.path or "/"
    while "//" in path:
        path = path.replace("//", "/")
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]

    kept = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if k.lower() not in _TRACKING_PARAMS]
    query = urlencode(sorted(kept), doseq=True)

    return urlunparse((scheme, netloc, path, "", query, ""))


def _segments(url: str) -> list[str]:
    path = urlparse(url).path
    return [s for s in path.split("/") if s]


def derive_templates(
    urls: Iterable[str],
    *,
    collapse_threshold: int = DEFAULT_COLLAPSE_THRESHOLD,
    root_collapse_threshold: int = ROOT_COLLAPSE_THRESHOLD,
) -> dict[str, str]:
    """Group URLs by path shape, learned from the corpus.

    Builds a trie of path segments and decides, per node, whether that position
    holds identifiers (rendered ``*``) or section names (kept literal). Two
    signals feed the decision - how many distinct siblings exist, and whether
    those siblings look like generated ids - because neither alone is reliable:
    counting fails on a shop with three products, and shape fails on categories
    named ``2024`` and ``2025``.

    Returns ``{url: template}``. A trailing ``?`` marks URLs carrying a query
    string, since a parameterised page often behaves like a different template.
    """
    url_list = list(dict.fromkeys(urls))
    if not url_list:
        return {}

    root: dict = {}
    for url in url_list:
        node = root
        for segment in _segments(url):
            node = node.setdefault(segment, {})

    templates: dict[str, str] = {}
    for url in url_list:
        node = root
        parts: list[str] = []
        for depth, segment in enumerate(_segments(url)):
            collapse = _should_collapse(node.keys(), depth, collapse_threshold, root_collapse_threshold)
            parts.append("*" if collapse else segment)
            node = node.get(segment, {})
        template = "/" + "/".join(parts) if parts else "/"
        if urlparse(url).query:
            template += "?"
        templates[url] = template
    return templates


def sample_evenly(items: Iterable[str], k: int) -> list[str]:
    """Deterministic, spread-out sample of at most ``k`` items.

    Sorted then evenly spaced rather than randomly drawn, so an audit rerun on an
    unchanged site cites exactly the same pages as evidence.
    """
    ordered = sorted(set(items))
    if k <= 0 or not ordered:
        return []
    if len(ordered) <= k:
        return ordered
    step = len(ordered) / k
    return [ordered[min(len(ordered) - 1, int(i * step))] for i in range(k)]


@dataclass
class CrawlResult:
    """What the sampler found, and what it deliberately did not look at."""

    seed: str
    pages: dict[str, ParsedPage] = field(default_factory=dict)
    depth: dict[str, int] = field(default_factory=dict)
    templates: dict[str, str] = field(default_factory=dict)
    universe: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    disallowed: int = 0
    stopped_early: Optional[str] = None

    #: Set True by the orchestrator only when --render was passed. When True,
    #: ``pages[url]`` is the JavaScript-executed re-parse and
    #: ``raw_measurements[url]`` holds the pre-render numbers so the
    #: js_dependent_content detector can compare the two.
    rendered: bool = False
    raw_measurements: dict[str, dict[str, float]] = field(default_factory=dict)

    # -- views --------------------------------------------------------------

    @property
    def fetched_urls(self) -> list[str]:
        return sorted(self.pages)

    def template_members(self) -> dict[str, list[str]]:
        """Every known URL grouped by template, fetched or not."""
        groups: dict[str, list[str]] = {}
        for url in self.universe:
            groups.setdefault(self.templates.get(url, "/"), []).append(url)
        return {t: sorted(urls) for t, urls in sorted(groups.items())}

    def fetched_by_template(self) -> dict[str, list[ParsedPage]]:
        """Fetched pages grouped by template - the basis of every ratio."""
        groups: dict[str, list[ParsedPage]] = {}
        for url, page in self.pages.items():
            groups.setdefault(self.templates.get(url, "/"), []).append(page)
        return {t: sorted(pages, key=lambda p: p.url) for t, pages in sorted(groups.items())}

    def pages_at_depth(self, depth: int) -> list[str]:
        return sorted(u for u, d in self.depth.items() if d == depth)

    @property
    def max_depth_reached(self) -> int:
        return max(self.depth.values(), default=0)

    def deepest_pages(self, minimum_depth: int) -> list[str]:
        return sorted(u for u, d in self.depth.items() if d >= minimum_depth)

    def measurements(self) -> dict[str, object]:
        members = self.template_members()
        fetched = self.fetched_by_template()
        return {
            "seed": self.seed,
            "pages_fetched": len(self.pages),
            "universe_size": len(self.universe),
            "template_count": len(members),
            "templates": {
                t: {"known": len(urls), "sampled": len(fetched.get(t, []))}
                for t, urls in members.items()
            },
            "max_depth_reached": self.max_depth_reached,
            "disallowed": self.disallowed,
            "stopped_early": self.stopped_early,
            "errors": list(self.errors),
        }


class Crawler:
    """Two-phase bounded sampler: breadth-first for structure, sitemap for reach."""

    def __init__(self, fetcher: Fetcher, budget: Optional[Budget] = None) -> None:
        self.fetcher = fetcher
        self.budget = budget or fetcher.budget

    def crawl(
        self,
        seed: str,
        *,
        sitemap_urls: Iterable[str] = (),
        per_template: int = 5,
        nav_share: float = 0.5,
        collapse_threshold: int = DEFAULT_COLLAPSE_THRESHOLD,
    ) -> CrawlResult:
        """Sample a site.

        ``nav_share`` splits the page budget: the first half maps navigation
        depth from the homepage, the second fills in templates the walk never
        reached. Without the split, a shallow crawl of a large site would spend
        everything on category listings and never fetch a product page - and the
        product template is usually where the findings are.

        ``per_template`` is a **fill target, not a cap**. The breadth-first pass
        runs before templates exist, so it may well have fetched twenty product
        pages already; those are kept, because a larger denominator makes a
        stronger ratio and discarding them would waste requests already spent.
        What the target guarantees is the floor: no template is left unsampled
        while budget remains. Total work stays bounded by ``budget.max_pages``.
        """
        seed_norm = normalize_url(seed)
        origin = origin_of(seed_norm)

        # Adopt the post-redirect host as the crawl origin. A seed of
        # ``example.com`` that 301s to ``www.example.com`` must crawl the site it
        # actually landed on, or the sitemap and the whole link graph read as
        # off-site. Costs one request, which _breadth_first would spend anyway.
        probe = self.fetcher.get(seed_norm, count_as_page=False)
        if probe is not None and probe.final_url and not same_site(probe.final_url, seed_norm):
            seed_norm = normalize_url(probe.final_url)
            origin = origin_of(seed_norm)
        elif probe is not None and probe.final_url and origin_of(normalize_url(probe.final_url)) != origin:
            # Same site, different host spelling (apex <-> www). Follow the
            # canonical one the server chose.
            seed_norm = normalize_url(probe.final_url)
            origin = origin_of(seed_norm)

        result = CrawlResult(seed=seed_norm)

        known = {normalize_url(u) for u in sitemap_urls if same_site(normalize_url(u), seed_norm)}
        known.add(seed_norm)

        nav_cap = max(1, int(self.budget.max_pages * nav_share))
        fan_out = _frontier_fan_out(nav_cap)
        self._breadth_first(seed_norm, origin, result, nav_cap, fan_out)

        # Templates are derived over everything known, not only what was fetched:
        # the sitemap usually reveals shapes the shallow walk never reached.
        universe = sorted(known | set(result.pages))
        result.universe = universe
        result.templates = derive_templates(universe, collapse_threshold=collapse_threshold)

        self._fill_templates(result, per_template)

        if self.budget.exhausted and result.stopped_early is None:
            result.stopped_early = self.budget.reason_exhausted()
        result.disallowed = self.budget.robots_disallowed
        return result

    # -- phase 1 ------------------------------------------------------------

    def _breadth_first(self, seed: str, origin: str, result: CrawlResult, cap: int,
                       fan_out: int = _MAX_FRONTIER_LINKS_PER_PAGE) -> None:
        queue: deque[tuple[str, int]] = deque([(seed, 0)])
        seen = {seed}

        while queue:
            if self.budget.exhausted or len(result.pages) >= cap:
                result.stopped_early = result.stopped_early or self.budget.reason_exhausted()
                return

            url, depth = queue.popleft()
            page = self._fetch_page(url, result)
            if page is None:
                continue
            result.depth[url] = depth

            if depth >= self.budget.max_depth:
                continue

            enqueued = 0
            for link in page.internal_links:
                if enqueued >= fan_out:
                    break
                target = normalize_url(link.href)
                if target in seen or not same_site(target, origin) or not looks_like_page(target):
                    continue
                seen.add(target)
                queue.append((target, depth + 1))
                enqueued += 1

    # -- phase 2 ------------------------------------------------------------

    def _fill_templates(self, result: CrawlResult, per_template: int) -> None:
        """Spend what is left making sure every template has a sample.

        Templates with no fetched page at all come first: an unsampled template
        is a blind spot, whereas a template with two pages instead of five merely
        has a smaller denominator.
        """
        members = result.template_members()
        fetched = {t: len(p) for t, p in result.fetched_by_template().items()}

        def shortfall(template: str) -> int:
            available = len(members[template])
            return min(per_template, available) - fetched.get(template, 0)

        ordered = sorted(
            members,
            key=lambda t: (fetched.get(t, 0) > 0, -shortfall(t), t),
        )

        for template in ordered:
            if self.budget.exhausted:
                result.stopped_early = result.stopped_early or self.budget.reason_exhausted()
                return
            need = shortfall(template)
            if need <= 0:
                continue
            candidates = [u for u in members[template] if u not in result.pages]
            for url in sample_evenly(candidates, need):
                if self.budget.exhausted:
                    result.stopped_early = result.stopped_early or self.budget.reason_exhausted()
                    return
                page = self._fetch_page(url, result)
                if page is not None and url not in result.depth:
                    # Reached from the sitemap, not by walking links, so its click
                    # depth from the homepage is genuinely unknown. Recorded as -1
                    # rather than 0, which would falsely claim it sits at the root.
                    result.depth[url] = -1

    # -- shared -------------------------------------------------------------

    def _fetch_page(self, url: str, result: CrawlResult) -> Optional[ParsedPage]:
        response = self.fetcher.get(url)
        if response is None:
            return None
        if not response.ok:
            result.errors.append(f"{url}: {response.error or f'HTTP {response.status}'}")
            return None
        page = parse(response.body, response.final_url, status=response.status)
        page.last_modified = response.header("Last-Modified") or ""
        result.pages[url] = page
        return page
