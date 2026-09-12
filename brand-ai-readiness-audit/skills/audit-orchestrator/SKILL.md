---
name: audit-orchestrator
description: Entrypoint of the brand-ai-readiness-audit marketplace. Given a
  website URL, performs one shared robots-aware crawl and dispatches the three
  detector skills (crawl-render-audit, freshness-corroboration, engagement-audit)
  against it, then aggregates, deduplicates, and prioritizes their findings into
  a single schema-valid audit report with proactive recommendations. Use when a
  general agent is asked to audit an arbitrary site for AI-discoverability and
  on-site engagement problems and produce one actionable report.
license: MIT
allowed-tools:
  - bash    # invokes python scripts/run.py <url> [--out PATH]
---

# audit-orchestrator

The single skill an invoking agent calls. Everything else in the marketplace is
consumed through this entrypoint; callers never talk to the detector skills
directly.

## When to use

- A user or upstream agent supplies a URL and asks for an AI-readiness audit.
- One consolidated report is wanted, not three separate ones.
- The audit must respect robots.txt, never modify the site, and finish inside a
  5-minute wall-clock budget.

Do not use if the caller only wants a single detector's output (they can invoke
`crawl-render-audit`, `freshness-corroboration`, or `engagement-audit` directly
in that case).

## Inputs

- **`url`** (required, positional) — Seed URL of the site to audit. Bare
  hostnames (`example.com`) are auto-normalised to `https://example.com`.
- **`--max-pages N`** (optional, default 20) — Cap on pages fetched during the
  shared crawl.
- **`--total-seconds S`** (optional, default 210) — Whole-audit wall-clock budget.
- **`--out PATH`** (optional) — Write the report JSON to this file; parent
  directories are created. Without `--out`, the report is printed to stdout.

## Procedure

1. **Normalise the URL** (`normalize_seed()`): prepend `https://` if no scheme;
   reject non-http(s) schemes with exit code 2.
2. **Construct a shared `Budget`** (max_pages, total_seconds, per_origin_delay)
   and a `Fetcher` that consults `robots.txt` before every request and again at
   every redirect hop.
3. **Fetch sitemaps** (`common.sitemap.fetch_sitemaps`) — the cheapest source
   of both inventory and freshness signals.
4. **Run one breadth-first crawl** (`common.link_crawler.Crawler.crawl`) that
   samples templates evenly under the shared budget.
5. **Guard clause:** if zero pages were fetched, emit a single critical
   "Audit could not run" finding with the correct diagnosis (robots unreadable
   / disallowed / seed hop failure) and record every detector as skipped in
   `coverage.checks_skipped`. Never fabricate negative findings from an empty
   crawl.
6. **Dispatch the three detector skills in-process**, each receiving the same
   `CrawlResult`, `SitemapResult`, `Fetcher`. Each skill returns
   `(findings, next_counter)`; the orchestrator collects all findings and each
   skill's `CHECKS_RUN` / `CHECKS_SKIPPED`.
7. **Deduplicate** on `(source_skill, title)` — two skills coincidentally
   emitting the same finding title are collapsed to one; two per-template
   findings from the same skill are kept because their `affected_urls` differ.
8. **Apply citation-relevance weighting** (`common.citation_relevance`) — a
   finding whose affected URLs are *all* post-decision templates (cart,
   checkout, account, login, wishlist, internal search, order tracking) is
   de-emphasised by one severity tier, with the reason appended to its
   evidence. The rubric ranks by blast radius, which is right for site health
   and inverted for citability: the field corpus scored a render gap on
   `/cart` above an article-template dead end. Nothing is suppressed;
   site-wide, unattributed and mixed-URL findings are never touched.
9. **Renumber** finding ids `F-001..F-NNN` in the merged, sorted order so the
   output is deterministic across runs.
10. **Generate proactive recommendations** (`common.recommendations.generate`) —
   contextual improvements that fire only when the site is already healthy
   enough for the recommendation to be meaningful (e.g. suggest `AggregateRating`
   only when `Product` JSON-LD already exists; suggest `hreflang` only for
   English-only SSR sites).
11. **Emit** the `Report`: `site`, `audited_at`, summary counts derived from
    the arrays, sorted findings, sorted recommendations, coverage block listing
    every check that ran or was skipped.

## Output

A single JSON document validating against
`references/report-schema.json`. Minimum shape (fields the schema requires):

```json
{
  "site": "https://example.com",
  "audited_at": "2026-09-20T14:32:00Z",
  "summary": {
    "total_findings": 6, "critical": 1, "high": 2, "medium": 3,
    "low": 0, "info": 0, "total_recommendations": 2
  },
  "findings": [
    {
      "id": "F-001",
      "title": "…",
      "severity": "critical|high|medium|low|info",
      "evidence": "observation with a ratio or a quoted value",
      "suggested_action": { "summary": "…", "priority": "…" },
      "category": "discoverability|engagement",
      "source_skill": "crawl-render-audit|freshness-corroboration|engagement-audit|audit-orchestrator"
    }
  ],
  "proactive_recommendations": [
    {
      "id": "R-001", "title": "…", "rationale": "why this helps",
      "suggested_action": { "summary": "…", "priority": "…" },
      "category": "…", "source_skill": "audit-orchestrator"
    }
  ],
  "coverage": {
    "checks_run": [ "…" ],
    "checks_skipped": [ { "check": "…", "reason": "…" } ],
    "pages_fetched": 15,
    "robots_disallowed_paths": 0,
    "elapsed_seconds": 20.1
  }
}
```

See `references/severity-rubric.md` for how severity is assigned and how it maps
to `suggested_action.priority`, and `references/report-schema.json` for the full
JSON Schema. Severity is not the same axis as confidence: see
`references/severity-rubric.md`'s "Confidence in the underlying mechanism"
section, each detector skill's own `references/confidence-notes.md`, and
`references/recommendation-confidence.md` for the five proactive
recommendations — every `UNVERIFIED` item across all of these is also listed
in `docs/needs-verification.md`.

## Scope: what this audit does and does not model

Citation is a five-stage funnel (crawlable → indexed → retrieved → selected →
cited). This marketplace observes the stages a crawler can observe: stage 1
thoroughly, stage 4 partially, stages 2 and 3 not at all. **No finding in this
report predicts citation, and a clean report is not a promise of one.**

Field research measured *why*: across 30 assistant pairs asked the identical
query, mean citation overlap is 0.073 and half the pairs share no domains at
all. Whether a site is cited is mostly a property of the retrieval run, not the
site. Full reasoning, the calibration reference class, and the worked
counter-example in
[`references/scope-and-calibration.md`](references/scope-and-calibration.md).

## Guardrails

- **Read-only.** The audit never POSTs, never authenticates, never modifies.
  Every HTTP call goes through `common.fetch.Fetcher`, which is `GET`-only.
- **Robots-aware.** Enforced at every redirect hop, not just at the seed.
- **Budgeted.** A shared wall-clock deadline prevents any lane from running past
  the 5-minute cap.
- **Deterministic.** Same site → byte-identical report (modulo `audited_at`).
