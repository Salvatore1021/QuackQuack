"""Robots-aware, budget-aware HTTP fetching. The only place this codebase talks
to the network.

Every guardrail the contest requires is enforced here rather than left to the
discipline of four separate check modules:

* **Read-only.** ``GET`` only. No POST, no form submission, no authentication,
  no cookie persistence between requests.
* **robots.txt respected.** Parsed once per origin and consulted before *every*
  request - including sitemap fetches, and again at **each hop of a redirect
  chain**, because a permitted URL can redirect into a disallowed one.
* **Not rate-abusing.** A politeness delay per origin, raised to the site's own
  ``Crawl-delay`` when it declares a longer one.
* **Bounded.** Response bodies are capped, so one oversized asset cannot consume
  the audit's whole time allowance.

Disallowed requests are counted, not silently dropped, so ``coverage`` can state
that a section was skipped out of compliance rather than leaving a reader to
assume it was examined and found clean.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Iterable, Optional
from urllib.parse import urlparse, urlunparse, urljoin
from urllib.robotparser import RobotFileParser

import requests

from .budget import Budget

__all__ = ["DEFAULT_USER_AGENT", "BROWSER_PROBE_USER_AGENT", "FetchResult",
           "looks_like_bot_challenge",
           "RobotsPolicy", "Fetcher", "origin_of"]

#: Identifies the crawler honestly and points at what it does. A site operator
#: reading their logs should be able to tell what hit them and why.
DEFAULT_USER_AGENT = (
    "brand-ai-readiness-audit/0.1 (read-only AI-readiness audit; respects robots.txt)"
)

#: A mainstream desktop browser string, used *only* by ``Fetcher.probe_status``
#: to answer one question: does this server treat a non-browser client
#: differently from a browser?
#:
#: This is deliberately a generic browser UA and never an impersonation of a
#: named crawler. Cloudflare and similar services allowlist *verified* bots by
#: IP and reverse DNS, so a 403 returned to a string claiming to be "GPTBot"
#: from an unverified address may simply mean "you are not GPTBot" - which
#: would make any finding built on it a false positive. Comparing our own
#: honest UA against a browser supports only the claim we can actually
#: substantiate: this origin serves browsers and refuses automated clients.
BROWSER_PROBE_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

_HTML_TYPES = ("text/html", "application/xhtml+xml")

#: Charset declared inside the document, used when the transport does not say.
_META_CHARSET_RE = re.compile(rb"""<meta[^>]+charset=["']?\s*([a-zA-Z0-9_\-]+)""", re.IGNORECASE)

#: Extensions never worth fetching as a page. Cheap pre-filter before a request
#: is spent; ``Content-Type`` is checked again after the response arrives.
_NON_PAGE_SUFFIXES = (
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".svg", ".ico", ".bmp",
    ".css", ".js", ".mjs", ".map", ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".pdf", ".zip", ".gz", ".tar", ".rar", ".7z", ".dmg", ".exe",
    ".mp4", ".webm", ".mov", ".avi", ".mp3", ".wav", ".ogg",
    ".csv", ".xls", ".xlsx", ".doc", ".docx", ".ppt", ".pptx",
)


def origin_of(url: str) -> str:
    """``https://a.example.com/x?y`` -> ``https://a.example.com``."""
    parts = urlparse(url)
    return urlunparse((parts.scheme, parts.netloc, "", "", "", ""))


def looks_like_page(url: str) -> bool:
    path = urlparse(url).path.lower()
    return not path.endswith(_NON_PAGE_SUFFIXES)


@dataclass(frozen=True)
class FetchResult:
    """One completed HTTP exchange."""

    url: str
    final_url: str
    status: int
    headers: dict[str, str]
    body: str
    content: bytes
    content_type: str
    elapsed: float
    redirect_chain: tuple[str, ...] = ()
    truncated: bool = False
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.error is None and 200 <= self.status < 300

    @property
    def is_html(self) -> bool:
        return any(t in self.content_type for t in _HTML_TYPES)

    @property
    def was_redirected(self) -> bool:
        return len(self.redirect_chain) > 1

    def header(self, name: str) -> Optional[str]:
        """Case-insensitive header lookup."""
        lowered = name.lower()
        for key, value in self.headers.items():
            if key.lower() == lowered:
                return value
        return None


#: Markers of an interstitial bot-protection challenge served in place of the
#: page. These are pages the origin returns (usually 403/503) to any client that
#: cannot execute JavaScript and solve a challenge. Detecting them matters
#: because the honest diagnosis is very different from "the site is down":
#: the content exists and humans see it, but every crawler without a JS runtime
#: - which includes several assistant crawlers - receives this instead.
_CHALLENGE_MARKERS = (
    "just a moment",              # Cloudflare interstitial title
    "cf-browser-verification",
    "challenge-platform",
    "cf_chl_opt",
    "checking your browser",
    "attention required! | cloudflare",
    "ddos protection by",
    "please enable javascript and cookies to continue",
)


def looks_like_bot_challenge(body: str, headers: Optional[dict] = None) -> bool:
    """Whether a response body is an interstitial bot-protection challenge."""
    if not body:
        return False
    lowered = body[:4000].lower()
    if any(marker in lowered for marker in _CHALLENGE_MARKERS):
        return True
    # cf-ray alone is not evidence - Cloudflare fronts a large share of the web
    # and serves plenty of legitimate 200s - so it only counts alongside a
    # refusal-shaped body.
    return False


@dataclass
class RobotsPolicy:
    """One origin's robots.txt, and what to do when it could not be read.

    Failure handling follows the widely-implemented convention, which is worth
    stating because the two failure modes are treated **oppositely**:

    * ``2xx`` - parse and obey.
    * ``4xx`` - no robots file exists, so nothing is restricted. Crawl freely.
    * ``5xx`` or a network error - the site *may* have restrictions that cannot
      currently be read. Assume everything is disallowed rather than risk
      crawling against a rule we simply failed to fetch.

    Guessing "allow" on a 5xx would be the convenient choice and the wrong one.
    """

    origin: str
    parser: Optional[RobotFileParser] = None
    status: Optional[int] = None
    fetch_error: Optional[str] = None
    sitemaps: tuple[str, ...] = ()
    crawl_delay: Optional[float] = None
    default_allow: bool = True

    def allows(self, url: str, user_agent: str) -> bool:
        if self.parser is None:
            return self.default_allow
        return self.parser.can_fetch(user_agent, url)

    @property
    def unreadable(self) -> bool:
        return self.parser is None and not self.default_allow


class Fetcher:
    """Budget-bound HTTP client. One instance per audit run."""

    def __init__(
        self,
        budget: Budget,
        *,
        user_agent: str = DEFAULT_USER_AGENT,
        session: Optional[requests.Session] = None,
    ) -> None:
        self.budget = budget.start()
        self.user_agent = user_agent
        self.session = session or requests.Session()
        self.session.headers.update({
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en;q=0.9,*;q=0.5",
        })
        self._robots: dict[str, RobotsPolicy] = {}
        self._last_hit: dict[str, float] = {}
        self._disallowed_urls: list[str] = []

    # -- robots -------------------------------------------------------------

    def robots_for(self, url: str) -> RobotsPolicy:
        """Fetch and cache one origin's policy. At most one request per origin."""
        origin = origin_of(url)
        cached = self._robots.get(origin)
        if cached is not None:
            return cached

        robots_url = f"{origin}/robots.txt"
        policy = RobotsPolicy(origin=origin)
        try:
            self._wait_for_politeness(origin)
            response = self.session.get(
                robots_url, timeout=self.budget.request_timeout, allow_redirects=True
            )
            policy.status = response.status_code
            self.budget.note_request(nbytes=len(response.content or b""), is_page=False)

            if 200 <= response.status_code < 300:
                parser = RobotFileParser()
                parser.parse(response.text.splitlines())
                policy.parser = parser
                policy.sitemaps = tuple(parser.site_maps() or ())
                delay = parser.crawl_delay(self.user_agent)
                policy.crawl_delay = float(delay) if delay else None
            elif 400 <= response.status_code < 500:
                policy.default_allow = True          # no file, no restrictions
            else:
                policy.default_allow = False         # 5xx: unreadable, assume restricted
        except requests.RequestException as exc:
            policy.fetch_error = f"{type(exc).__name__}: {exc}"
            policy.default_allow = False             # unreachable: assume restricted
            self.budget.note_error()

        self._robots[origin] = policy
        return policy

    def allowed(self, url: str) -> bool:
        return self.robots_for(url).allows(url, self.user_agent)

    @property
    def disallowed_urls(self) -> tuple[str, ...]:
        return tuple(self._disallowed_urls)

    def declared_sitemaps(self, url: str) -> tuple[str, ...]:
        return self.robots_for(url).sitemaps

    # -- politeness ---------------------------------------------------------

    def _wait_for_politeness(self, origin: str) -> None:
        """Sleep just long enough since this origin was last touched.

        The delay is charged to the budget, because time spent being polite is
        time not spent auditing and the caps have to account for it.
        """
        policy = self._robots.get(origin)
        delay = self.budget.per_origin_delay
        if policy is not None and policy.crawl_delay:
            delay = max(delay, policy.crawl_delay)

        last = self._last_hit.get(origin)
        if last is not None:
            wait = delay - (time.monotonic() - last)
            if wait > 0:
                # Never sleep past the deadline; an over-long Crawl-delay should
                # end the audit gracefully, not blow the runtime cap.
                wait = min(wait, max(0.0, self.budget.remaining))
                if wait > 0:
                    time.sleep(wait)
                    self.budget.note_delay(wait)
        self._last_hit[origin] = time.monotonic()

    # -- fetching -----------------------------------------------------------

    def get(
        self,
        url: str,
        *,
        allow_non_html: bool = False,
        count_as_page: bool = True,
        retries: int = 1,
        user_agent: Optional[str] = None,
    ) -> Optional[FetchResult]:
        """Fetch one URL, or return ``None`` if it could not or should not be fetched.

        ``None`` means "no result", never "empty page": callers must distinguish
        a page that returned nothing from a page that was never requested.
        """
        if self.budget.exhausted:
            return None
        if not allow_non_html and not looks_like_page(url):
            return None

        started = time.monotonic()
        chain: list[str] = []
        current = url

        for _hop in range(self.budget.max_redirects + 1):
            # Robots is re-checked at every hop. A permitted URL redirecting into
            # a disallowed path is exactly how a well-meaning crawler ends up
            # somewhere it was asked not to go.
            if not self.allowed(current):
                self._disallowed_urls.append(current)
                self.budget.note_disallowed()
                return None

            chain.append(current)
            response = self._request_once(current, retries=retries, user_agent=user_agent)
            if response is None:
                return FetchResult(
                    url=url, final_url=current, status=0, headers={}, body="",
                    content=b"", content_type="", elapsed=time.monotonic() - started,
                    redirect_chain=tuple(chain), error="request failed",
                )

            if response.is_redirect or response.status_code in (301, 302, 303, 307, 308):
                location = response.headers.get("Location")
                response.close()   # released before the next hop; the body is not needed
                if not location:
                    break
                current = urljoin(current, location)
                continue
            break
        else:
            return FetchResult(
                url=url, final_url=current, status=0, headers={}, body="",
                content=b"", content_type="", elapsed=time.monotonic() - started,
                redirect_chain=tuple(chain), error="too many redirects",
            )

        try:
            content, truncated = self._read_capped(response)
        except (requests.RequestException, OSError) as exc:
            # stream=True means the body arrives here, outside the retry loop in
            # _request_once. A connection dropped mid-body is a failed fetch for
            # this URL and nothing more.
            self.budget.note_error()
            response.close()
            return FetchResult(
                url=url, final_url=current, status=response.status_code,
                headers=dict(response.headers), body="", content=b"",
                content_type="", elapsed=time.monotonic() - started,
                redirect_chain=tuple(chain),
                error=f"body read failed: {type(exc).__name__}",
            )
        content_type = (response.headers.get("Content-Type") or "").lower()
        self.budget.note_request(nbytes=len(content), is_page=count_as_page)

        if not allow_non_html and not any(t in content_type for t in _HTML_TYPES):
            # Served something that is not a page after all. The request is spent
            # and accounted for, but there is nothing here to parse.
            return FetchResult(
                url=url, final_url=response.url, status=response.status_code,
                headers=dict(response.headers), body="", content=content,
                content_type=content_type, elapsed=time.monotonic() - started,
                redirect_chain=tuple(chain), truncated=truncated,
                error="non-HTML content type",
            )

        return FetchResult(
            url=url,
            final_url=response.url,
            status=response.status_code,
            headers=dict(response.headers),
            body=self._decode(content, response),
            content=content,
            content_type=content_type,
            elapsed=time.monotonic() - started,
            redirect_chain=tuple(chain),
            truncated=truncated,
        )

    def probe_status(self, url: str, *, user_agent: str) -> Optional[int]:
        """Return the HTTP status this origin gives ``url`` for ``user_agent``.

        A single robots-gated, politeness-delayed GET that is never counted as
        a page and never parsed. Its only job is to compare how a server treats
        different clients, so redirects are followed and only the final status
        is reported. Returns ``None`` when robots disallows the URL, the budget
        is out of time, or the request could not be made at all - none of which
        are evidence about the server's treatment of clients.
        """
        if self.budget.out_of_time or not self.allowed(url):
            return None
        headers = dict(self.session.headers)
        headers["User-Agent"] = user_agent
        try:
            self._wait_for_politeness(origin_of(url))
            response = self.session.get(
                url,
                timeout=self.budget.request_timeout,
                allow_redirects=True,
                headers=headers,
            )
        except requests.RequestException:
            return None
        self.budget.note_request(nbytes=len(response.content or b""), is_page=False)
        return response.status_code

    def get_bytes(self, url: str) -> Optional[FetchResult]:
        """Fetch a non-HTML resource (sitemaps, robots) without page accounting."""
        return self.get(url, allow_non_html=True, count_as_page=False)

    # -- internals ----------------------------------------------------------

    def _request_once(self, url: str, *, retries: int,
                      user_agent: Optional[str] = None) -> Optional[requests.Response]:
        origin = origin_of(url)
        attempt = 0
        while True:
            if self.budget.out_of_time:
                return None
            try:
                self._wait_for_politeness(origin)
                headers = None
                if user_agent and user_agent != self.user_agent:
                    headers = {"User-Agent": user_agent}
                return self.session.get(
                    url,
                    timeout=self.budget.request_timeout,
                    allow_redirects=False,   # followed manually, so robots applies per hop
                    stream=True,
                    headers=headers,
                )
            except (requests.RequestException, OSError):
                # OSError covers what urllib3 does not always wrap: ssl.SSLError
                # and its EOF/timeout subclasses, socket.timeout (TimeoutError in
                # 3.10+), and connection resets. One flaky host must degrade to a
                # skipped URL, never take down an audit of the whole site.
                self.budget.note_error()
                attempt += 1
                # One retry, and only for transport-level failures. A 4xx/5xx is a
                # finding about the site, not something to hammer.
                if attempt > retries or not self.budget.can_afford(2.0):
                    return None
                time.sleep(min(0.5, max(0.0, self.budget.remaining)))

    def _read_capped(self, response: requests.Response) -> tuple[bytes, bool]:
        cap = self.budget.max_response_bytes
        chunks: list[bytes] = []
        total = 0
        truncated = False
        for chunk in response.iter_content(chunk_size=16384):
            if not chunk:
                continue
            chunks.append(chunk)
            total += len(chunk)
            if total >= cap:
                truncated = True
                break
        response.close()
        return b"".join(chunks)[:cap], truncated

    @staticmethod
    def _decode(content: bytes, response: requests.Response) -> str:
        """Decode a body from bytes we already hold.

        Deliberately does not use ``response.apparent_encoding`` - that property
        reads ``response.content``, which raises once the body has been consumed
        by the streaming size cap above.

        It also does not trust ``response.encoding`` unaccompanied: ``requests``
        defaults ``text/*`` with no declared charset to ISO-8859-1, which turns
        every UTF-8 page into mojibake. Since a core measurement here is how much
        readable text a page contains, mis-decoding would corrupt the numbers the
        render-gap check depends on - including on ordinary English pages that
        carry curly quotes, dashes or currency symbols.

        Order: declared charset, then the document's own meta charset, then UTF-8,
        then a permissive fallback.
        """
        ctype = (response.headers.get("Content-Type") or "").lower()
        charset = response.encoding if "charset=" in ctype else None

        if not charset:
            match = _META_CHARSET_RE.search(content[:4096])
            if match:
                charset = match.group(1).decode("ascii", errors="ignore")

        for candidate in (charset, "utf-8", "cp1252"):
            if not candidate:
                continue
            try:
                return content.decode(candidate)
            except (LookupError, UnicodeDecodeError):
                continue
        return content.decode("utf-8", errors="replace")

    # -- reporting ----------------------------------------------------------

    def coverage_notes(self) -> dict[str, object]:
        """Robots-related facts a report should disclose."""
        unreadable = [o for o, p in self._robots.items() if p.unreadable]
        return {
            "origins_seen": sorted(self._robots),
            "robots_unreadable_origins": sorted(unreadable),
            "robots_disallowed_paths": self.budget.robots_disallowed,
            "disallowed_sample": sorted(self._disallowed_urls)[:10],
        }
