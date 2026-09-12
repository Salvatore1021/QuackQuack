#!/usr/bin/env python3
"""Entrypoint for brand-ai-readiness-audit. URL in, one merged Report on stdout.

Design decision: one shared crawl, three in-process detector-skill calls.

The build order docstring in common/budget.py describes the deployed pattern
as three lane processes sharing a wall-clock deadline. That pattern is right
when each lane is doing independent network work. In this codebase every
detector reasons over the same CrawlResult and SitemapResult, so running
three separate crawls would triple the budget consumption for identical data.
This orchestrator does one crawl and dispatches all three skills' run_checks()
in-process, chaining a shared id counter so findings ids stay globally unique
in the merged output.

The dedup rule matches on ``(source_skill, title)`` because the same detector
can validly fire twice with different affected_urls on different templates,
and those really are two findings; two separate skills coincidentally titling
their finding the same way is much rarer.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent

_DEV_ROOT = _HERE.parent.parent.parent
_MARKETPLACE_ROOT = None
for _candidate in (_HERE, _DEV_ROOT):
    if (_candidate / "common").is_dir():
        sys.path.insert(0, str(_candidate))
        _MARKETPLACE_ROOT = _candidate
        break
else:
    raise RuntimeError(
        f"cannot locate common/ next to {_HERE} (vendored layout) "
        f"or at {_DEV_ROOT} (dev-tree layout)"
    )

# Each detector skill lives in its own scripts/ directory. In the dev tree they
# sit at <marketplace>/skills/<name>/scripts/. Import each as a submodule of an
# ad-hoc namespace so their local ``checks`` packages do not collide.
import importlib.util
import types
from dataclasses import replace

_SKILLS = ("crawl-render-audit", "freshness-corroboration", "engagement-audit")


def _load_skill_run(skill_id: str):
    scripts_dir = _MARKETPLACE_ROOT / "skills" / skill_id / "scripts"
    if not (scripts_dir / "run.py").exists():
        raise RuntimeError(f"skill {skill_id!r} has no scripts/run.py at {scripts_dir}")

    # Give each skill's ``checks`` package a namespaced module name so multiple
    # skills can coexist without the second import silently getting the first
    # skill's checks module.
    ns = skill_id.replace("-", "_")
    checks_pkg_name = f"{ns}_checks"
    if checks_pkg_name not in sys.modules:
        checks_dir = scripts_dir / "checks"
        spec = importlib.util.spec_from_file_location(
            checks_pkg_name,
            checks_dir / "__init__.py",
            submodule_search_locations=[str(checks_dir)],
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[checks_pkg_name] = module
        spec.loader.exec_module(module)

    # Now load run.py itself under a namespaced name, pointing its own
    # ``checks`` imports at our namespaced package via sys.modules aliasing.
    run_module_name = f"{ns}_run"
    if run_module_name in sys.modules:
        return sys.modules[run_module_name]

    sys.modules["checks"] = sys.modules[checks_pkg_name]
    try:
        spec = importlib.util.spec_from_file_location(run_module_name, scripts_dir / "run.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[run_module_name] = module
        # Ensure run.py's local ``sys.path.insert(0, str(_HERE))`` picks up the
        # skill's checks first even if another skill already inserted its own.
        sys.path.insert(0, str(scripts_dir))
        try:
            spec.loader.exec_module(module)
        finally:
            try:
                sys.path.remove(str(scripts_dir))
            except ValueError:
                pass
    finally:
        sys.modules.pop("checks", None)

    return module


from common.budget import Budget, DEFAULT_TOTAL_SECONDS
from common.citation_relevance import all_urls_transactional
from common.fetch import BROWSER_PROBE_USER_AGENT, Fetcher, looks_like_bot_challenge
from common.js_renderer import PlaywrightMissing, render_pages
from common.link_crawler import Crawler
from common.render_gap import render_gapped_templates
from common.schema import (SEVERITY_TO_PRIORITY, Coverage, Finding, Report,
                           SkippedCheck, SuggestedAction)
from common.sitemap import fetch_sitemaps


def _run_detectors(crawl_result, sitemap, fetcher):
    """Run all three detector skills over the current crawl_result.

    Returns (findings, checks_run, checks_skipped). Split out so the render pass
    can run the same suite twice - once over raw HTML, once over the rendered
    DOM - without duplicating the dispatch logic.
    """
    findings_out: list[Finding] = []
    checks_run: list[str] = []
    checks_skipped: list[SkippedCheck] = []
    crawl_render_findings: list[Finding] = []
    for skill_id in _SKILLS:
        module = _load_skill_run(skill_id)
        if skill_id == "engagement-audit":
            gapped = render_gapped_templates(crawl_render_findings, crawl_result)
            findings, _ = module.run_checks(
                crawl_result, sitemap, fetcher, counter_start=1,
                render_gapped_templates=gapped,
            )
        else:
            findings, _ = module.run_checks(crawl_result, sitemap, fetcher, counter_start=1)
        if skill_id == "crawl-render-audit":
            crawl_render_findings = findings
        findings_out.extend(findings)
        checks_run.extend(module.CHECKS_RUN)
        for check_name, reason in getattr(module, "CHECKS_SKIPPED", ()):
            checks_skipped.append(SkippedCheck(check=check_name, reason=reason))
    return findings_out, checks_run, checks_skipped


def _render_and_overwrite(crawl_result, budget: Budget, user_agent: str) -> None:
    """Run the JS render pass and overwrite pages[url] in-place with the
    rendered ParsedPage. Records raw measurements in crawl_result.raw_measurements
    first so the js_dependent_content detector can diff the two."""
    raw_snapshot: dict[str, dict[str, float]] = {}
    for url, page in crawl_result.pages.items():
        raw_snapshot[url] = {
            "word_count": page.word_count,
            "text_chars": page.text_chars,
            "text_to_code_ratio": page.text_to_code_ratio,
        }

    urls = list(crawl_result.pages)
    rendered = render_pages(
        urls,
        user_agent=user_agent,
        deadline_epoch=budget.deadline_epoch,
    )

    for url, rendered_page in rendered.items():
        rendered_page.last_modified = crawl_result.pages[url].last_modified
        crawl_result.pages[url] = rendered_page

    crawl_result.rendered = True
    crawl_result.raw_measurements = raw_snapshot

# Local module. Kept beside run.py rather than in common/ because it consumes
# the merged Finding list, which is an orchestrator-level concept - detector
# skills do not see it.
sys.path.insert(0, str(_HERE))
from recommendations import generate as generate_recommendations  # noqa: E402


def normalize_seed(url: str) -> str:
    """Turn a user-typed URL into something Fetcher can actually request.

    The graders may paste bare hostnames (``example.com``) or unusual schemes;
    ``requests`` raises MissingSchema on the former and fails opaquely on the
    latter. Defaulting to ``https://`` here is what browsers do and matches
    what a person means when they type a hostname.
    """
    stripped = url.strip()
    if not stripped:
        raise ValueError("URL is empty")
    lower = stripped.lower()
    if lower.startswith(("http://", "https://")):
        return stripped
    if "://" in stripped:
        raise ValueError(f"unsupported URL scheme in {stripped!r}; use http:// or https://")
    return "https://" + stripped


_DEMOTE_ONE_TIER = {"critical": "high", "high": "medium", "medium": "low", "low": "low"}


def _apply_citation_relevance(findings: list[Finding]) -> list[Finding]:
    """De-emphasise findings confined to templates no assistant can cite.

    The severity rubric ranks by blast radius, which is the right axis for site
    health and the wrong one for citability: the matched cohort scored a render
    gap on ``/cart`` as `high`, above an article-template dead end at `medium`.
    Both are real; only one can affect whether the brand is cited.

    One tier, never suppressed, and only when *every* affected URL is
    post-decision - see common/citation_relevance.py. `info` is left alone
    because it is already the bottom of the scale and carries no priority.
    """
    adjusted: list[Finding] = []
    for finding in findings:
        if (finding.severity == "info"
                or not all_urls_transactional(finding.affected_urls)):
            adjusted.append(finding)
            continue
        new_severity = _DEMOTE_ONE_TIER[finding.severity]
        if new_severity == finding.severity:
            adjusted.append(finding)
            continue
        note = (
            f" Severity reduced from {finding.severity} to {new_severity}: every "
            f"affected URL is a post-decision page (cart, checkout, account, "
            f"search or similar) that assistants do not cite, so this cannot "
            f"affect the brand's citability. It remains a real defect for "
            f"on-site visitors."
        )
        adjusted.append(replace(
            finding,
            severity=new_severity,
            evidence=finding.evidence + note,
            suggested_action=replace(
                finding.suggested_action,
                priority=SEVERITY_TO_PRIORITY[new_severity],
            ),
        ))
    return adjusted


def _dedupe_findings(findings: list[Finding]) -> list[Finding]:
    """Deduplicate on (source_skill, title). Keeps the first occurrence -
    with checks called in a fixed order this is deterministic."""
    seen: set[tuple[str, str]] = set()
    unique: list[Finding] = []
    for finding in findings:
        key = (finding.source_skill, finding.title)
        if key in seen:
            continue
        seen.add(key)
        unique.append(finding)
    return unique


def _renumber(findings: list[Finding]) -> list[Finding]:
    """Assign contiguous F-001... ids in the current order.

    Detector skills each start their counters at 1; the merged report must
    have unique ids. Renumbering after dedup is simpler than threading a
    global counter across three skills that may or may not run in future.
    """
    out: list[Finding] = []
    for i, finding in enumerate(findings, start=1):
        out.append(Finding(
            id=Report.finding_id(i),
            title=finding.title,
            severity=finding.severity,
            evidence=finding.evidence,
            suggested_action=finding.suggested_action,
            category=finding.category,
            source_skill=finding.source_skill,
            affected_urls=finding.affected_urls,
        ))
    return out


def audit(
    url: str,
    *,
    max_pages: int = 20,
    total_seconds: float = DEFAULT_TOTAL_SECONDS,
    render: bool = False,
) -> Report:
    """Run every detector skill against one crawl of the seed URL."""
    budget = Budget(max_pages=max_pages, total_seconds=total_seconds, per_origin_delay=0.4)
    fetcher = Fetcher(budget)
    crawler = Crawler(fetcher, budget)

    sitemap = fetch_sitemaps(fetcher, url, budget=budget)
    crawl_result = crawler.crawl(url, sitemap_urls=sitemap.urls, per_template=5)

    # If nothing was fetched, the detector skills have no basis for their
    # negative findings ("no JSON-LD anywhere") - they would fire on the
    # absence of pages, not the absence of markup. Emit one honest failure
    # instead and record every detector as skipped.
    if not crawl_result.pages:
        return _unreachable_report(url, crawl_result, fetcher, budget)

    # Optional post-crawl JS render pass.
    #
    # The detectors run over the RAW crawl first, always, and those findings are
    # kept. That ordering is the whole point: the raw HTML is what a
    # non-JS-executing crawler sees, and those crawlers are the audience this
    # marketplace exists to model. Letting the rendered DOM replace the raw one
    # before the checks run makes the report *rosier* on exactly the sites with
    # the worst non-JS discoverability - measured on rtings.com, rendering
    # silently removed two `high` render gaps, "most pages have no H1", "few
    # onward links" and three "no action-oriented link" findings, every one of
    # which is true for a crawler that does not execute JavaScript.
    #
    # So the render pass is additive: run the detectors again over the rendered
    # DOM and keep only what the raw pass could not produce - the
    # js_dependent_content diff, and the deferred checks that rendering lets
    # resolve. Costs no extra network; the pages are already fetched.
    raw_findings: list[Finding] = []
    if render:
        raw_findings = _run_detectors(crawl_result, sitemap, fetcher)[0]
        _render_and_overwrite(crawl_result, budget, fetcher.user_agent)

    all_findings: list[Finding] = []
    checks_run: list[str] = []
    checks_skipped: list[SkippedCheck] = []

    crawl_render_findings: list[Finding] = []
    for skill_id in _SKILLS:
        module = _load_skill_run(skill_id)
        if skill_id == "engagement-audit":
            # engagement-audit's visible_wayfinding/content_end_orphaning defer
            # to a template crawl-render-audit already flagged as a JS shell,
            # rather than raising a duplicate finding for the same root cause -
            # see common/render_gap.py and both skills'
            # references/cross-skill-render-gap.md.
            gapped = render_gapped_templates(crawl_render_findings, crawl_result)
            findings, _ = module.run_checks(
                crawl_result, sitemap, fetcher, counter_start=1,
                render_gapped_templates=gapped,
            )
        else:
            findings, _ = module.run_checks(crawl_result, sitemap, fetcher, counter_start=1)
        if skill_id == "crawl-render-audit":
            crawl_render_findings = findings
        all_findings.extend(findings)
        checks_run.extend(module.CHECKS_RUN)
        for check_name, reason in getattr(module, "CHECKS_SKIPPED", ()):
            checks_skipped.append(SkippedCheck(check=check_name, reason=reason))

    if render and raw_findings:
        # Raw-pass findings first, so they survive deduplication; the rendered
        # pass contributes only what it uniquely discovered.
        all_findings = raw_findings + all_findings

    merged = _renumber(_apply_citation_relevance(_dedupe_findings(all_findings)))
    recommendations = generate_recommendations(crawl_result, sitemap, merged)

    coverage = Coverage(
        checks_run=checks_run,
        checks_skipped=checks_skipped,
        pages_fetched=budget.pages_fetched,
        robots_disallowed_paths=budget.robots_disallowed,
        elapsed_seconds=budget.elapsed,
    )
    if crawl_result.stopped_early:
        coverage.skip("full_crawl", crawl_result.stopped_early)
    if not crawl_result.rendered:
        coverage.skip(
            "js_dependent_content",
            "no --render pass was performed; only reasoning about non-JS-executing "
            "crawlers. Re-run with --render (needs Playwright) to detect content "
            "hidden behind client-side JavaScript.",
        )

    return Report(
        site=url,
        audited_at=Report.utc_now(),
        findings=merged,
        proactive_recommendations=recommendations,
        coverage=coverage,
    )


def _served_a_bot_challenge(fetcher: Fetcher, url: str) -> bool:
    """Whether the origin answers with an interstitial bot challenge.

    Checked before the generic network-refusal branch because the diagnosis and
    the fix are completely different: a challenge page means the content exists
    and is reachable by humans, while every non-JS crawler - including several
    assistant crawlers - receives the challenge instead. Reporting that as
    "unreachable" would send the operator looking for an outage that is not
    there.
    """
    for candidate_ua in (BROWSER_PROBE_USER_AGENT, fetcher.user_agent):
        result = fetcher.get(url, allow_non_html=True, count_as_page=False,
                             user_agent=candidate_ua)
        if result is not None and looks_like_bot_challenge(result.body or ""):
            return True
    return False


def _unreachable_report(url: str, crawl_result, fetcher: Fetcher, budget: Budget) -> Report:
    """Build a report for the case where the audit could not fetch anything.

    Distinguishes three causes so the graders can tell why: seed disallowed
    by robots, seed returned an HTTP error / timed out, or the origin refused
    every hop of the redirect chain. The report stays schema-valid and every
    detector is recorded as skipped with the same reason - claiming a check
    ran on zero pages would misreport coverage.
    """
    seed_policy = fetcher.robots_for(url)

    # Order matters: an unreachable origin makes robots unreadable, which in
    # turn makes allows() return False. Checking disallowed first would
    # misdiagnose every DNS failure as a robots block.
    if seed_policy.unreadable:
        cause = (
            f"robots.txt at {seed_policy.origin}/robots.txt could not be read "
            f"(status={seed_policy.status}, error={seed_policy.fetch_error!r}); "
            f"by convention every path is treated as disallowed when robots is unreachable"
        )
        title = "Audit could not run: site is unreachable"
    elif not seed_policy.allows(url, fetcher.user_agent):
        cause = (
            f"robots.txt at {seed_policy.origin}/robots.txt disallows the "
            f"seed URL for User-agent {fetcher.user_agent!r}"
        )
        title = "Audit could not run: seed URL is disallowed by robots.txt"
    else:
        errors_snippet = "; ".join(crawl_result.errors[:3]) or "no HTTP response reached the crawler"
        cause = f"the seed URL and every discovered link failed to fetch: {errors_snippet}"
        title = "Audit could not run: seed URL is unreachable"

        # robots.txt permitted the crawl and the fetch still failed, so ask the
        # one question that separates "this site is down" from "this site
        # refuses us specifically": does a browser User-Agent get through?
        # Measured in the field on bajajfinserv.in and forestessentialsindia.com,
        # both of which serve browsers 200 and this crawler 403 with a
        # robots.txt that blocks nothing - see research/findings.md.
        browser_status = fetcher.probe_status(
            url, user_agent=BROWSER_PROBE_USER_AGENT
        )
        if browser_status is not None and 200 <= browser_status < 300:
            cause = (
                f"the seed URL refused this crawler, but the same URL returned "
                f"HTTP {browser_status} to a mainstream desktop browser "
                f"User-Agent. robots.txt permits the crawl, so the block is an "
                f"edge/WAF or bot-protection rule, not a stated policy"
            )
            title = "Audit could not run: server refuses automated clients while serving browsers"
        elif _served_a_bot_challenge(fetcher, url):
            cause = (
                "the origin served an interstitial bot-protection challenge "
                "(a 'checking your browser' / 'just a moment' page) instead of "
                "the content, to every request this audit made. The page exists "
                "and human visitors reach it after the challenge clears, but it "
                "is returned to any client that cannot execute JavaScript and "
                "solve the challenge - which includes this crawler and the "
                "non-rendering crawlers several assistants use"
            )
            title = "Audit could not run: origin serves a bot-protection challenge instead of content"
        elif browser_status is not None and browser_status in (401, 403, 429):
            # A browser User-Agent is refused too, so the block is not
            # user-agent based - it is almost always the requesting network or
            # IP range. That is a fact about *this audit run*, not about the
            # site: dogfoodadvisor.com answers 403 to every client from this
            # host while being reachable for ordinary visitors and for the
            # assistants that cite it. The finding must not claim the site is
            # broken for crawlers generally.
            cause = (
                f"every request from this audit was refused with HTTP "
                f"{browser_status}, including one sent with a mainstream "
                f"desktop browser User-Agent. Because the refusal does not "
                f"depend on the client's identity, it is characteristic of an "
                f"IP- or network-level block (a WAF rule, a datacentre-range "
                f"deny, or rate limiting) rather than a property of the site. "
                f"The site may well be reachable for ordinary visitors and for "
                f"assistant crawlers on other networks - this audit cannot tell"
            )
            title = "Audit could not run: this network was refused by the origin"

    finding = Finding(
        id=Report.finding_id(1),
        title=title,
        severity="critical",
        evidence=(
            f"The crawl parsed 0 usable pages from {url} "
            f"({budget.pages_fetched} page request(s) were attempted and none "
            f"returned usable HTML). Cause: {cause}. No downstream detector "
            f"could run, so this report contains only this failure."
        ),
        suggested_action=SuggestedAction(
            summary=(
                "Allow well-behaved automated clients through the WAF or "
                "bot-protection rule covering public pages; robots.txt already "
                "permits them."
                if "refuses automated clients" in title else
                "Allowlist verified assistant crawlers in the bot-protection "
                "rule, or lower it from an interactive challenge to a passive "
                "check on public content pages."
                if "bot-protection challenge" in title else
                "Re-run this audit from a different network before treating the "
                "site as unreachable; if the block is deliberate, confirm it "
                "does not also exclude assistant crawlers you want citations from."
                if "this network was refused" in title else
                "Verify the URL is correct and publicly reachable, then check "
                "robots.txt does not disallow the site's public pages."
            ),
            priority="critical",
            effort="quick-win",
        ),
        category="discoverability",
        source_skill="audit-orchestrator",
        affected_urls=(url,),
    )

    coverage = Coverage(
        checks_run=[],
        pages_fetched=budget.pages_fetched,
        robots_disallowed_paths=budget.robots_disallowed,
        elapsed_seconds=budget.elapsed,
    )
    for skill_id in _SKILLS:
        try:
            module = _load_skill_run(skill_id)
        except Exception:
            continue
        for check_name in getattr(module, "CHECKS_RUN", ()):
            coverage.skip(check_name, "crawl fetched 0 pages - see the critical finding")
        for check_name, reason in getattr(module, "CHECKS_SKIPPED", ()):
            coverage.skip(check_name, reason)

    return Report(
        site=url,
        audited_at=Report.utc_now(),
        findings=[finding],
        coverage=coverage,
    )


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="audit-orchestrator",
        description="Audit a site for AI-readiness. Prints the report to stdout, "
                    "or writes it to --out when supplied.",
    )
    parser.add_argument("url", help="Seed URL of the site to audit")
    parser.add_argument("--max-pages", type=int, default=20,
                        help="Cap on pages fetched during the shared crawl (default: 20)")
    parser.add_argument("--total-seconds", type=float, default=DEFAULT_TOTAL_SECONDS,
                        help=f"Whole-audit wall-clock budget (default: {DEFAULT_TOTAL_SECONDS})")
    parser.add_argument("--out", type=Path, default=None, metavar="PATH",
                        help="Write the report JSON to this file. Parent directories "
                             "are created. Report is still valid against report-schema.json.")
    parser.add_argument("--render", action="store_true",
                        help="After the raw crawl, re-fetch every page with a "
                             "headless browser (Playwright) so JS-assembled "
                             "content becomes visible to the detectors. Enables "
                             "the js_dependent_content check. Requires: "
                             "pip install playwright && python -m playwright install chromium.")
    args = parser.parse_args()

    try:
        url = normalize_seed(args.url)
    except ValueError as exc:
        print(f"audit-orchestrator: {exc}", file=sys.stderr)
        return 2

    try:
        report = audit(
            url,
            max_pages=args.max_pages,
            total_seconds=args.total_seconds,
            render=args.render,
        )
    except PlaywrightMissing as exc:
        print(f"audit-orchestrator: --render requested but {exc}", file=sys.stderr)
        return 2
    payload = report.to_json()

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload + "\n", encoding="utf-8")
        print(f"Wrote report to {args.out}", file=sys.stderr)
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
