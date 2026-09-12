"""Which templates can plausibly be cited by an assistant, and which cannot.

The severity rubric ranks a finding by **blast radius** - site-wide beats
template beats page. That is the right axis for site health and the wrong one
for the question this marketplace exists to answer. The matched cohort made the
gap concrete: a render gap on ``/cart`` was scored ``high``, outranking an
article-template dead end scored ``medium``. No assistant will ever cite a
shopping cart, so the ordering was backwards for the reader's actual purpose.

This module adds a second axis. A finding confined to templates a visitor only
reaches *after* choosing to transact - cart, checkout, account, login, wishlist,
internal search results - is real, but it cannot affect whether the brand gets
cited, so it is de-emphasised by one severity tier and told why in its own
evidence line. Nothing is suppressed: the finding still appears, still carries
its evidence, and a reader who cares about cart hygiene can still act on it.

Deliberately conservative. A finding is only de-emphasised when **every**
affected URL is transactional; anything site-wide, mixed, or unattributed keeps
the severity its check assigned.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

__all__ = ["TRANSACTIONAL_PATTERN", "is_transactional_url", "all_urls_transactional"]

#: Path segments that mark a page as post-decision. Matched per path segment so
#: ``/account`` matches but ``/accountability-report`` does not, and
#: ``/products/searchlight-candle`` is not mistaken for a search results page.
_TRANSACTIONAL_SEGMENTS = (
    "cart", "carts", "checkout", "checkouts", "basket", "bag",
    "account", "accounts", "my-account", "myaccount", "my_account",
    "customer-account", "your-account", "login", "signin", "sign-in", "register",
    "signup", "sign-up", "password", "logout",
    "order", "orders", "order-status", "track-order", "tracking",
    "wishlist", "wishlists", "favourites", "favorites", "compare",
    "search", "searchresults", "search-results",
    "returns", "refund", "refunds", "payment", "payments", "billing",
    "admin", "customer-preferences", "preferences",
    # Auth/session plumbing. Added after a Shopify store surfaced findings on
    # /customer_authentication/redirect and /authentication/login - real
    # defects, but on infrastructure endpoints no assistant will ever cite.
    "authentication", "customer_authentication", "auth", "oauth", "sso",
    "callback", "redirect", "session", "logout",
)

TRANSACTIONAL_PATTERN = re.compile(
    r"(?:^|/)(?:" + "|".join(re.escape(s) for s in _TRANSACTIONAL_SEGMENTS) + r")(?:/|$|\?|#)",
    re.IGNORECASE,
)


def is_transactional_url(url: str) -> bool:
    """Whether a URL (or a template glob like ``/cart/*``) is post-decision.

    Template strings are accepted as-is: they are path-shaped already, and the
    glob segments (``*``) never match a transactional keyword.
    """
    if not url:
        return False
    path = urlsplit(url).path if "://" in url else url
    return bool(TRANSACTIONAL_PATTERN.search(path))


def all_urls_transactional(urls) -> bool:
    """True only when there is at least one URL and every one is transactional.

    An empty list means the finding is site-wide or unattributed, which must
    never be de-emphasised - absence of URLs is not evidence of irrelevance.
    """
    urls = [u for u in (urls or ()) if u]
    return bool(urls) and all(is_transactional_url(u) for u in urls)
