---
name: freshness-corroboration
description: Detects why an assistant repeats outdated or untrusted facts about
  a brand — stale or absent modification signals and entity-identity ambiguity.
  Called by the audit-orchestrator entrypoint against a shared CrawlResult; can
  also run standalone. Superseded-claim corroboration against external sources
  is explicitly deferred to a documented human protocol and recorded as skipped
  in coverage, rather than faked.
license: MIT
allowed-tools:
  - bash    # invokes python scripts/run.py <url> for standalone use
---

# freshness-corroboration

Covers the two failure modes that keep assistants quoting stale or wrong facts
even when a page has been fetched:

- The site never signals when its content changes, so a fresher fetch loses
  the trust contest against a training snapshot.
- The site never declares who it is in a form that lets an assistant
  cross-check identity, so its facts get merged with a similarly-named entity's.

## When to use

- The audit-orchestrator dispatches this skill against every audit's shared
  crawl.
- A caller wants a standalone freshness / entity-identity audit and does not
  need render or engagement signals.

## Inputs

Same as `crawl-render-audit`: `crawl_result`, `sitemap`, `fetcher`, optional
`counter_start`. Standalone form is `python scripts/run.py <url>`.

## Procedure

Three checks run, plus one deliberately-skipped check that is recorded in
coverage.

1. **`modification_signals`** (`scripts/checks/modification_signals.py`)
   - **high** — no modification signal anywhere: no sitemap `<lastmod>`, no
     JSON-LD `dateModified`/`datePublished` across the crawl. An assistant
     cannot tell whether a freshly fetched page is newer than what it already
     remembers.
   - **medium** — newest modification signal across sitemap + JSON-LD is more
     than 365 days old. The site reads as abandoned even if it is not.

2. **`entity_identity`** (`scripts/checks/entity_identity.py`)
   - **high** — no `Organization` / `LocalBusiness` / `Corporation` / `Store` /
     `OnlineStore` / `Restaurant` JSON-LD declared anywhere. Every entity-
     ambiguity incident downstream starts here.
   - **medium** — entity JSON-LD present but no `sameAs` links to authoritative
     external profiles (Wikipedia, Wikidata, LinkedIn, Crunchbase, official
     social). Assistants have no independent corroboration for the identity
     claim.

3. **`fact_freshness_delta`** (`scripts/checks/fact_freshness_delta.py`)
   - **medium** — on a page-majority, the three modification signals (HTTP
     `Last-Modified`, JSON-LD `dateModified`, sitemap `<lastmod>`) diverge
     by more than 180 days. An assistant citing the stale signal repeats a
     superseded "last updated" claim.

4. **`superseded_claims_corroboration`** — **skipped by design.** Cross-checking
   whether external sources still repeat a stale fact requires querying live
   assistants (ChatGPT / Perplexity / Gemini) and Google, none of which the
   marketplace can call autonomously without violating the recommend-only
   guardrail. The protocol lives at `research/tier_b_c_queries.md` and this
   skill records it as skipped in `coverage.checks_skipped` with that reason
   so no downstream reader mistakes silence for a clean check.

## Output

A list of `Finding` objects. Standalone `run.py` also records
`superseded_claims_corroboration` in `coverage.checks_skipped` with the reason.

## Guardrails

Same as the marketplace: `GET`-only, per-hop robots enforcement, size-capped
responses, shared budget. No external corroboration is attempted; if a claim
cannot be checked from the page and sitemap alone, it is stated as skipped
rather than approximated.
