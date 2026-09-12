"""Content-end-orphaning detector: does a long-form page offer anywhere to
go once the reader finishes it?

`dead_ends.py` only counts *total* internal links per page (threshold 5) - a
page with a normal header/footer navigation trivially clears that bar even
if the article body itself ends with nothing: no "related posts," no "read
next," no "you might also like." A reader who finishes the content an
assistant linked them to and finds only global chrome, not an on-topic next
step, is a distinct and common on-site bounce pattern `dead_ends.py`'s
link-count threshold cannot see.

**Severity: `medium`. A raise to `high` was tried and reverted.**

Cohort #1 (brand storefronts) made this look like the one check that separated
cited from ignored sites - 7/7 ignored vs 2/5 cited, Fisher exact p = 0.046 -
and it was raised to `high` on that basis. Cohort #2, a larger and independent
replication on editorial publishers, did not reproduce it: 8/10 ignored vs 5/9
cited, p = 0.259. Pooling the two gives p = 0.026, but that is carried entirely
by the smaller first cohort, and the better-powered test is the one that failed.

It was reverted rather than left raised, because the corpus's own "cited" label
turned out to be mostly noise: across 30 assistant pairs asked the identical
query, mean domain-level Jaccard overlap is 0.073 and half the pairs share
**zero** domains (`research/findings.md`, Finding 11). Tuning severity to
correlate with a label that unreliable is fitting to noise.

The rubric argument for `high` is independent of the correlation and still
arguable - a template whose long-form pages offer no on-topic next step is a
page type failing a funnel step. It is left at `medium` until there is evidence
that survives replication.

**Runs against** whatever DOM `crawl_result.pages[url].soup` already holds -
raw HTML by default, the Playwright-rendered DOM after a `--render` pass -
the same contract every other engagement-audit check follows. This check
performs no fetch or render pass of its own; a raw-HTML pass over a page
whose related-content module is populated only after a client-side fetch
will correctly report "no post-content links found in this HTML" - that is
accurate, useful evidence about what a non-JS-executing crawler sees, not a
false positive, as long as it does not duplicate a whole-page render-gap
finding that already explains the same root cause (see the cross-skill rule
below).

**Cross-skill rule.** A template already named in ``render_gapped_templates``
(see ``common/render_gap.py`` and ``references/cross-skill-render-gap.md``)
- i.e. one where crawl-render-audit already found the *entire page* is a JS
shell - is not scored normally unless a ``--render`` pass already ran
(``crawl_result.rendered``); instead this emits a single ``info``-severity
finding naming the render-gap finding it defers to. This only applies when
the whole template is already flagged; a page whose main body is
server-rendered but whose related-content widget alone depends on JS is a
different, non-duplicate observation and is scored normally.
"""
from __future__ import annotations

import re

from typing import Optional

from common.link_crawler import CrawlResult
from common.parse_html import ParsedPage
from common.schema import Finding, Report, SuggestedAction

__all__ = ["check_content_end_orphaning"]

_LONGFORM_WORDS = 400
_MIN_TEMPLATE_SAMPLE = 2
_MAJORITY = 0.5
_CHROME_TAGS = ("nav", "header", "footer")


#: Vocabulary that marks a genuine "where to go next" navigation module, in a
#: class, an id, or a heading.
#:
#: Deliberately narrow. An earlier, looser version matched the bare word
#: "recommend", which fired on ``<h2>TL;DR Recommendations</h2>`` - a *content*
#: heading on a buying guide, not a navigation module - and would have
#: suppressed genuine dead-end findings. Each alternative below has to look like
#: onward navigation, not like an article talking about recommendations.
_RELATED_VOCAB = re.compile(
    r"related"
    r"|read[-_ ]?next|up[-_ ]?next"
    r"|more[-_ ]?(from|articles|posts|stories|reads|like[-_ ]?this)"
    r"|you[-_ ]?m(ay|ight)[-_ ]?(also[-_ ]?)?like"
    r"|similar[-_ ]?(articles|posts|products|reads|content)"
    r"|popular[-_ ]?(posts|articles|reads)"
    r"|(keep|continue)[-_ ]?reading"
    r"|recommended[-_ ]?(for[-_ ]?you|reading|articles|posts)",
    re.I,
)

#: A module has to actually offer choices, not link once to a tag page.
_MIN_RELATED_LINKS = 2


def _has_related_module(content_root) -> bool:
    """Whether the content root carries a recognisable related-content module.

    The positional rule below ("links after the last <p>") is a proxy, and it is
    fragile in one specific way that showed up across the field corpus: a page
    can place its related module *before* a trailing paragraph - a date stamp, an
    author bio, a disclaimer - and the proxy then reports zero onward links on a
    page that plainly has them. blog.hubspot.com is the worked example: an
    <h2>Related Articles</h2> module inside <main>, followed by a "Jul 02, 2025"
    paragraph, giving 0 links after the last <p> on a 10,500-word article.

    So before reporting a dead end, look for the module directly. Anything that
    names itself with related-content vocabulary and carries at least
    ``_MIN_RELATED_LINKS`` anchors counts, wherever it sits in the flow.
    """
    for element in content_root.find_all(True):
        identifier = " ".join(filter(None, [
            " ".join(element.get("class") or []), element.get("id") or "",
        ]))
        if identifier and _RELATED_VOCAB.search(identifier):
            if len(element.find_all("a")) >= _MIN_RELATED_LINKS:
                return True

    for heading in content_root.find_all(re.compile(r"^h[1-6]$")):
        if not _RELATED_VOCAB.search(heading.get_text(" ", strip=True)):
            continue
        following = 0
        for sibling in heading.find_all_next():
            if sibling is None:
                break
            if getattr(sibling, "name", None) == "a":
                following += 1
                if following >= _MIN_RELATED_LINKS:
                    return True
    return False


def _post_content_links(page: ParsedPage) -> Optional[list]:
    """Links appearing after the last paragraph, inside the content root.

    Returns ``None`` when the page's structure gives no basis for a verdict
    (no ``<main>``/``<article>``, or no ``<p>`` inside it) rather than
    treating that as zero links - a page this check cannot parse is not
    evidence of a defect.
    """
    if page.soup is None:
        return None
    content_root = page.soup.find("main") or page.soup.find("article")
    if content_root is None:
        return None
    if _has_related_module(content_root):
        # An onward path exists; where it sits relative to the last paragraph is
        # a layout detail, not a defect. Reported as "not a dead end".
        return ["related-module"]
    paragraphs = content_root.find_all("p")
    if not paragraphs:
        return None
    last_p = paragraphs[-1]

    descendants = list(content_root.descendants)
    idx = next((i for i, d in enumerate(descendants) if d is last_p), None)
    if idx is None:
        return None

    links = []
    for node in descendants[idx + 1:]:
        if getattr(node, "name", None) != "a":
            continue
        if any(anc.name in _CHROME_TAGS for anc in node.parents if anc is not content_root):
            continue
        links.append(node)
    return links


def _longform_by_template(crawl_result: CrawlResult) -> dict[str, list[ParsedPage]]:
    longform: dict[str, list[ParsedPage]] = {}
    for template, pages in crawl_result.fetched_by_template().items():
        if len(pages) < _MIN_TEMPLATE_SAMPLE:
            continue
        long_pages = [p for p in pages if p.word_count >= _LONGFORM_WORDS]
        if len(long_pages) / len(pages) >= _MAJORITY:
            longform[template] = pages
    return longform


def check_content_end_orphaning(
    crawl_result: CrawlResult,
    counter_start: int = 1,
    render_gapped_templates: dict[str, str] = None,
) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    counter = counter_start
    render_gapped_templates = render_gapped_templates or {}

    if not crawl_result.pages:
        return findings, counter

    for template, pages in sorted(_longform_by_template(crawl_result).items()):
        deferred_title = render_gapped_templates.get(template)
        if deferred_title and not crawl_result.rendered:
            findings.append(Finding(
                id=Report.finding_id(counter),
                title=f"Content-end-orphaning evidence insufficient on template {template}",
                severity="info",
                evidence=(
                    f"Template {template!r} has an open crawl-render-audit "
                    f"finding ({deferred_title!r}) that already covers this "
                    f"raw HTML. Whether a related-content module exists "
                    f"cannot be established until this template is "
                    f"re-audited with --render; no separate "
                    f"content_end_orphaning finding is raised for "
                    f"{template!r} to avoid double-counting the same "
                    f"missing-content root cause."
                ),
                suggested_action=SuggestedAction(
                    summary=(
                        "Re-run the audit with --render to get a rendered-"
                        "DOM verdict on related-content links for this "
                        "template."
                    ),
                    priority="low",
                    details=(
                        "This is a scope limit, not a defect: resolve the "
                        "underlying render-gap finding first, then re-audit "
                        "to see whether related/next-content links are "
                        "present once the page's real content is visible."
                    ),
                    effort="quick-win",
                ),
                category="engagement",
                source_skill="engagement-audit",
                affected_urls=tuple(sorted(p.url for p in pages))[:10],
            ))
            counter += 1
            continue

        evaluable = [(p, _post_content_links(p)) for p in pages]
        evaluable = [(p, links) for p, links in evaluable if links is not None]
        if len(evaluable) < _MIN_TEMPLATE_SAMPLE:
            continue    # not enough parseable structure to render a verdict

        offenders = sorted(p.url for p, links in evaluable if not links)
        if len(offenders) / len(evaluable) < _MAJORITY:
            continue

        findings.append(Finding(
            id=Report.finding_id(counter),
            title=f"No related/next content after the article on template {template}",
            severity="medium",
            evidence=(
                f"{len(offenders)}/{len(evaluable)} sampled long-form pages "
                f"(word_count >= {_LONGFORM_WORDS}) on template {template!r} "
                f"have zero links appearing after the last paragraph of "
                f"body content, inside <main>/<article> - no \"related "
                f"posts,\" \"read next,\" or \"you might also like\" module. "
                f"Only site-wide header/footer navigation follows the "
                f"article. A reader who finishes this page has no on-topic "
                f"path forward, only a way back to the homepage."
            ),
            suggested_action=SuggestedAction(
                summary=(
                    "Add a related-content or next-article module inside "
                    "the main content area, after the body text."
                ),
                priority="medium",
                effort="template-change",
            ),
            category="engagement",
            source_skill="engagement-audit",
            affected_urls=tuple(offenders[:10]),
        ))
        counter += 1

    return findings, counter
