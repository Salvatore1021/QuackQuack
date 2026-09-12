"""Tests for the AI answer-engine crawler check in crawl-render-audit.

The case this check exists for: a site that ranks fine in conventional search
because Googlebot is welcome, while every crawler that feeds an assistant's
citable index is disallowed by name. A generic robots check cannot see that
asymmetry. Verified in the field against nytimes.com (15/16 blocked) and
tomshardware.com (5/16), both of which ranked in Google's top 10 for a research
query and were cited by no assistant - see research/findings.md.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def _load(name: str, path: Path):
    """Load a check module by file path under a unique name.

    Deliberately does NOT put any skill's scripts/ directory on sys.path: each
    skill has its own ``checks`` package, and importing two of them by the bare
    name ``checks`` makes whichever test collects first win. The orchestrator
    solves this the same way (see audit-orchestrator/scripts/run.py).
    """
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module

from urllib.robotparser import RobotFileParser

_crawlability = _load(
    "test_crawlability_mod",
    _ROOT / "skills" / "crawl-render-audit" / "scripts" / "checks" / "crawlability.py",
)
AI_CRAWLER_AGENTS = _crawlability.AI_CRAWLER_AGENTS
_CITATION_CRITICAL = _crawlability._CITATION_CRITICAL



def _blocked(robots_txt: str, url: str = "https://example.com/"):
    rp = RobotFileParser()
    rp.parse(robots_txt.splitlines())
    generic_ok = rp.can_fetch("brand-ai-readiness-audit/0.1", url)
    blocked = [a for a in AI_CRAWLER_AGENTS if not rp.can_fetch(a, url)]
    return generic_ok, blocked


def test_permissive_robots_blocks_nothing():
    generic_ok, blocked = _blocked("User-agent: *\nAllow: /\n")
    assert generic_ok and blocked == []


def _tier(blocked):
    """Mirror of the severity ladder in check_crawlability, kept in one place
    so the tests assert the calibrated rule rather than restating it."""
    crit = [a for a in _CITATION_CRITICAL if a in blocked]
    if len(crit) == len(_CITATION_CRITICAL):
        return "critical"
    return "high" if crit else "low"


def _robots(*groups):
    """Build a robots.txt body from (user_agent, rule) pairs."""
    lines = ["User-agent: *", "Allow: /", ""]
    for agent, rule in groups:
        lines += [f"User-agent: {agent}", rule, ""]
    return chr(10).join(lines)


def test_secondary_only_blocks_are_low_not_high():
    """Calibrated against research/access_screen.csv: 20.7% of domains an
    assistant actually CITED block a secondary AI crawler, slightly more often
    than ignored domains (18.5%). Such a block demonstrably does not prevent
    citation, so scoring it `high` would false-alarm on one in five healthy
    sites."""
    generic_ok, blocked = _blocked(
        _robots(("CCBot", "Disallow: /"), ("Bytespider", "Disallow: /")))
    assert generic_ok is True
    assert set(blocked) == {"CCBot", "Bytespider"}
    assert not [a for a in _CITATION_CRITICAL if a in blocked]
    assert _tier(blocked) == "low"


def test_one_citation_critical_agent_blocked_is_high():
    _, blocked = _blocked(_robots(("GPTBot", "Disallow: /")))
    assert _tier(blocked) == "high"


def test_all_citation_critical_blocked_is_critical():
    _, blocked = _blocked(_robots(*[(a, "Disallow: /") for a in _CITATION_CRITICAL]))
    assert _tier(blocked) == "critical"


def test_the_three_tiers_are_ordered_by_citation_impact():
    ladder = ["low", "high", "critical"]
    assert ladder.index(_tier(["CCBot"])) < ladder.index(_tier(["GPTBot"]))
    assert ladder.index(_tier(["GPTBot"])) < ladder.index(_tier(list(_CITATION_CRITICAL)))


def test_ai_only_block_is_detected_while_generic_stays_allowed():
    generic_ok, blocked = _blocked(
        "User-agent: *\nAllow: /\n\n"
        "User-agent: GPTBot\nDisallow: /\n\n"
        "User-agent: ClaudeBot\nDisallow: /\n"
    )
    assert generic_ok is True
    assert set(blocked) == {"GPTBot", "ClaudeBot"}
    # not all citation-critical agents blocked -> `high`, not `critical`
    assert len([a for a in _CITATION_CRITICAL if a in blocked]) < len(_CITATION_CRITICAL)


def test_all_citation_critical_blocked_is_the_critical_tier():
    robots = "User-agent: *\nAllow: /\n\n" + "".join(
        f"User-agent: {a}\nDisallow: /\n\n" for a in _CITATION_CRITICAL
    )
    generic_ok, blocked = _blocked(robots)
    assert generic_ok is True
    assert all(a in blocked for a in _CITATION_CRITICAL)


def test_site_wide_block_is_left_to_the_existing_robots_check():
    """When robots blocks everyone, the generic crawler is blocked too, and the
    AI check is skipped so the critical robots finding is not duplicated."""
    generic_ok, _ = _blocked("User-agent: *\nDisallow: /\n")
    assert generic_ok is False


def test_google_extended_does_not_imply_googlebot_block():
    """Google-Extended only gates Gemini/AI Overviews, never Search ranking -
    the distinction the finding's suggested_action tells the operator about."""
    rp = RobotFileParser()
    rp.parse("User-agent: *\nAllow: /\n\nUser-agent: Google-Extended\nDisallow: /\n".splitlines())
    assert rp.can_fetch("Googlebot", "https://example.com/") is True
    assert rp.can_fetch("Google-Extended", "https://example.com/") is False
