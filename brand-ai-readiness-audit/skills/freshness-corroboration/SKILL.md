---
name: freshness-corroboration
description: Detects why an assistant repeats outdated, untrusted, or
  conflated facts about a brand — stale or absent modification signals,
  entity-identity ambiguity, and (when a search capability is wired in)
  absence of independent third-party corroboration for the brand's identity.
  Called by the audit-orchestrator entrypoint against a shared CrawlResult;
  can also run standalone. External corroboration is dependency-injected and
  off by default, so the default audit stays deterministic and needs no
  external service; superseded-claim corroboration against live assistants
  remains deferred to a documented human protocol and recorded as skipped in
  coverage, rather than faked.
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

Three checks always run. A fourth runs only when the caller supplies a
search capability; otherwise it is recorded as skipped in coverage. A fifth,
narrower external check remains out of scope entirely (see below).

1. **`modification_signals`** (`scripts/checks/modification_signals.py`)
   - **high** — no modification signal anywhere: no sitemap `<lastmod>`, no
     JSON-LD `dateModified`/`datePublished` across the crawl. An assistant
     cannot tell whether a freshly fetched page is newer than what it already
     remembers.
   - **medium** — newest modification signal across sitemap + JSON-LD is more
     than 365 days old. The site reads as abandoned even if it is not.
   - **info** — the *audited page itself* carries a JSON-LD publication date
     within the last 30 days. Search engines index new pages within days;
     assistant retrieval indexes lag well behind, so a page this new can rank
     in conventional search and still be absent from every assistant index
     with nothing wrong with it. The 30-day window is a reporting convention,
     **not a calibrated threshold** — the field corpus (n=6) puts the real
     boundary somewhere under 12 days, which is far too little to set a
     constant, so nothing is scored above `info` on it.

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

4. **`sameas_profiles`** (`scripts/checks/external_corroboration.py`) — the
   slice of off-page corroboration that needs **no search provider**: the site
   nominates its own corroborating sources in `Organization.sameAs`, and each
   one is a URL that can simply be fetched.
   - **medium** — a declared `sameAs` URL does not resolve. The external
     profile the site itself nominates as proof of identity is gone, and it
     fails silently because nothing on the site looks wrong.
   - **low** — a `sameAs` resolves but contains no distinctive token from the
     declared brand name. Scored `low` deliberately: a profile that renders its
     name client-side can trip this without being wrong.
   Capped at 5 profiles per audit, robots-gated and budget-charged like every
   other request.

5. **`external_corroboration`** (`scripts/checks/external_corroboration.py`)
   — **dependency-injected, off by default.** No search adapter ships with
   the marketplace and the CLI has no flag to enable one: confirming that the
   wider web mentions a brand is a quick manual search, and bundling a SERP
   dependency would cost either an API key or a scraper that breaks under rate
   limiting.
   - **info** — *always emitted on a default run.* The report states that
     off-page corroboration was not assessed and tells the reader to run the
     search themselves, so a reader scanning findings cannot mistake "we never
     looked" for "nothing is wrong". This is the only finding in the
     marketplace that reports a scope limit rather than a defect on the
     audited site.
   - When an integrator *does* inject a `search_fn`, a provider returning
     **zero** results emits **nothing** — an empty result is indistinguishable
     from a blocked or rate-limited provider, so it must never become a
     "nothing corroborates this brand" finding. Absence of evidence is not
     evidence of absence.
 Extracts the brand name from
   entity JSON-LD (or the page title as a fallback) and, only if the caller
   passed a `search_fn` to `run_checks()`/`audit()`, runs one query against
   whatever search capability that function wraps.
   - **high** — zero independent-domain results for the brand name. Nothing
     on the wider web corroborates the brand exists at all.
   - **medium** — independent results exist, but none of the domains the
     site declares via `sameAs` appear among them; the declared identity
     sources may be stale or unauthoritative.
   - This is the marketplace's one intentionally non-deterministic check:
     each finding's evidence states the exact query and an `as of` timestamp
     rather than claiming the same byte-for-byte reproducibility the rest of
     the report guarantees. See `references/external-corroboration.md` for
     the `SearchFn` contract, why it is injected rather than a bundled SERP
     call, and how an integrator wires one in. Standalone CLI use and every
     call the audit-orchestrator makes supply no `search_fn`, so the default
     audit is unaffected and this check contributes only an honest
     `coverage.checks_skipped` line, same as before.

6. **`superseded_claims_corroboration`** — **out of scope, not just skipped.**
   Cross-checking whether *live assistants* (ChatGPT / Perplexity / Gemini)
   still repeat a specific stale fact requires querying those assistants
   directly, which stays a documented human protocol at
   `research/tier_b_c_queries.md` rather than an automated check, regardless
   of whether a `search_fn` is supplied. `external_corroboration` above
   covers a narrower, automatable slice of the same Appendix-D problem
   (does anything independent corroborate the brand's identity at all) —
   it does not replace this one.

## Output

A list of `Finding` objects. Standalone `run.py` records
`external_corroboration` in `coverage.checks_skipped` unless a `search_fn`
was supplied, and always records `superseded_claims_corroboration` skipped
with its reason.

See `references/confidence-notes.md` for how sure we are that fixing each of
the checks above actually produces the claimed benefit (separate from
severity) — several of this skill's claims are about how an assistant
internally weighs conflicting or absent freshness/identity signals, which no
vendor documents; those are marked unverified rather than guessed at.

## Field evidence

The entity-collision study (name proximity matters, dictionary-word collisions
do not) and the cross-template fact-contradiction gap are written up in
[`references/field-evidence.md`](references/field-evidence.md).

## Guardrails

Same as the marketplace: `GET`-only, per-hop robots enforcement, size-capped
responses, shared budget. No external corroboration is attempted by default;
if a claim cannot be checked from the page and sitemap alone, it is stated as
skipped rather than approximated. When a caller opts in via `search_fn`, that
function's own network calls are the caller's responsibility, not this
skill's — the marketplace itself still makes none.
