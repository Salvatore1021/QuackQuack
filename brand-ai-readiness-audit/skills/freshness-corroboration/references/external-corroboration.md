# External corroboration: the one optional, non-deterministic check

`checks/external_corroboration.py` is the single place in this marketplace
that looks *off* the audited site to answer Appendix D's question: does the
wider web independently repeat this brand's identity, or does it exist only
on its own domain? Every other check in the marketplace reasons only over
what was fetched from the target site, which is what keeps the default audit
deterministic, self-contained, and free of any external service dependency
(the contest's own guardrails: "the marketplace manifest should be
self-contained - no external service needed to resolve it").

Those two goals - real web corroboration, and a marketplace that needs
nothing beyond `requests`/`beautifulsoup4` to run - are in tension. This
check resolves the tension by dependency injection instead of a hard-coded
vendor call:

- The shipped marketplace has **no SERP API key, no new pip package, and no
  network call this check makes on its own.**
- `run_checks()` / `audit()` accept an optional `search_fn`. Standalone CLI
  use (`python scripts/run.py <url>`, and every call the audit-orchestrator
  makes) never supplies one, so the default report is exactly as
  deterministic as the rest of the marketplace and this check contributes a
  single honest line to `coverage.checks_skipped`.
- An integrator who *does* want live corroboration - running this skill
  inside a host agent that already has its own web-search tool, or wiring in
  a specific SERP provider for a standing deployment - supplies a `search_fn`
  and gets real findings back. Nothing else in the skill changes.

## The interface

```python
from typing import TypedDict

class SearchHit(TypedDict):
    url: str
    title: str
    snippet: str

SearchFn = Callable[[str], list[SearchHit]]
```

Called once per audit, with a single quoted-phrase query for the brand name
extracted from the crawl (`'"<brand>"'`). Return whatever independent results
your provider surfaces - only `hit["url"]` is read; `title`/`snippet` are
reserved for a future, more targeted query (e.g. matching a specific claim's
text) and safe to leave empty today.

## When no provider is configured (the default, and the shipped behaviour)

No search adapter ships with this marketplace and the CLI has no flag to enable
one — checking whether the wider web corroborates a brand is a ten-second
manual search, and automating it would mean either an API key the grading
environment may not have or a scraper that breaks under rate limiting.

What the check does instead is emit one `info` finding recording that off-page
corroboration was **not assessed**, with a suggested action telling the reader
to run the search themselves. Previously this was a silent no-op visible only
in `coverage.checks_skipped`, where a reader scanning the findings list would
read the absence as health. Since the entire subject of this report is whether
assistants will cite the site, "we never looked off-site" is itself worth
stating in the findings.

### Absence of evidence is not evidence of absence

When an integrator *does* inject a `search_fn`, the check emits **nothing** if
the provider returns zero results, and only raises "no independent source
corroborates this brand" when the provider returned real results that were
*all* on the audited domain. A provider that is rate-limited, blocked or
misconfigured returns an empty list, which is indistinguishable from a brand
with genuinely no coverage — treating it as the latter fired a false `high`
finding on every failed lookup. Covered by
`tests/test_external_corroboration.py::test_empty_provider_result_emits_no_finding`.

## Wiring your own (the interface is unchanged)

```python
# Your own adapter - the same shape the shipped ones implement.
import os
import requests

def serpapi_search(query: str) -> list[dict]:
    resp = requests.get(
        "https://serpapi.com/search",
        params={"q": query, "api_key": os.environ["SERP_API_KEY"], "num": 10},
        timeout=10,
    )
    resp.raise_for_status()
    return [
        {"url": r.get("link", ""), "title": r.get("title", ""), "snippet": r.get("snippet", "")}
        for r in resp.json().get("organic_results", [])
    ]

from freshness_corroboration.scripts.run import audit
report = audit("https://example.com", search_fn=serpapi_search)
```

A host agent that already exposes its own search tool (the "general AI
agent" the contest brief assumes is pointed at the site) can equally pass a
`search_fn` that calls that tool directly - no vendor lock-in either way.

## Why this, and not a bundled SERP call

- **Determinism.** `audit-orchestrator/SKILL.md` guarantees "same site ->
  byte-identical report." A live search result varies run to run, by
  provider, and by region - fine for an opt-in enrichment, wrong for a check
  that runs by default on every audit.
- **Self-containment.** The submission ships as a `<=50MB` zip with `pip
  install -r requirements.txt` as its only setup step; a bundled vendor
  dependency would require an API key the grading environment is not known
  to have, and a network egress path a sandboxed audit is not guaranteed to
  have either.
- **Scope discipline.** `superseded_claims_corroboration` (cross-checking a
  specific fact against what live assistants currently say) still requires
  querying ChatGPT/Perplexity/Gemini directly, which stays out of scope for
  the reasons in `research/tier_b_c_queries.md`. Brand-name corroboration via
  a generic search provider is a narrower, achievable slice of the same
  problem, which is what this check targets instead.

## Evidence honesty when active

Every finding this check emits states the exact query and an `as of`
timestamp, and its `suggested_action.details` says the result is
point-in-time and provider-dependent. This mirrors how `coverage` already
discloses scope for skipped checks: the report should never claim more
certainty than a live search result actually has.
