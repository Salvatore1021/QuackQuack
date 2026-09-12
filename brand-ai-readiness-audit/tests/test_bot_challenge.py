"""An interstitial bot challenge must be diagnosed as such, not as an outage.

dogfoodadvisor.com answers every request from this audit - including one with a
mainstream browser User-Agent - with Cloudflare's "Just a moment..." JavaScript
interstitial, HTTP 403, and that includes /robots.txt. Two assistants cite the
site, so the content plainly exists and is reachable.

Reporting that as "seed URL is unreachable" sends the operator looking for an
outage that is not there. The honest diagnosis is that the origin returns a
challenge to any client without a JavaScript runtime - which is a real
discoverability problem, with a completely different fix.
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from common.fetch import looks_like_bot_challenge

CLOUDFLARE = (
    '<!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title>'
    '<meta http-equiv="Content-Type" content="text/html; charset=UTF-8">'
    '</head><body><div class="cf-browser-verification"></div></body></html>'
)


def test_cloudflare_interstitial_is_recognised():
    assert looks_like_bot_challenge(CLOUDFLARE)


def test_other_challenge_phrasings_are_recognised():
    for body in ("<html><title>Checking your browser before accessing</title>",
                 "<html><body>Attention Required! | Cloudflare</body>",
                 "<html><body>Please enable JavaScript and cookies to continue</body>"):
        assert looks_like_bot_challenge(body), body


def test_an_ordinary_403_is_not_a_challenge():
    """A plain Forbidden page is a refusal, not an interstitial. Conflating them
    would attach the wrong remediation."""
    assert not looks_like_bot_challenge(
        "<html><body><h1>403 Forbidden</h1><p>nginx</p></body></html>")


def test_real_content_is_never_a_challenge():
    assert not looks_like_bot_challenge(
        "<html><body><h1>Best dog food for large breeds</h1>"
        "<p>Our editors reviewed 40 brands...</p></body></html>")


def test_empty_body_is_not_a_challenge():
    assert not looks_like_bot_challenge("")
    assert not looks_like_bot_challenge(None or "")


def test_cloudflare_alone_does_not_imply_a_challenge():
    """Cloudflare fronts a large share of the web and serves plenty of ordinary
    200s, so its presence must never be the signal by itself."""
    assert not looks_like_bot_challenge(
        "<html><body>Served via Cloudflare CDN. Welcome to our shop.</body></html>")
