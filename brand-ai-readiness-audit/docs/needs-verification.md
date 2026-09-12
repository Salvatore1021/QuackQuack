# Needs verification

Every claim across `brand-ai-readiness-audit`'s `SKILL.md` and `references/`
files labeled `UNVERIFIED — needs field check` in the per-skill
`confidence-notes.md` files (plus `audit-orchestrator/references/
recommendation-confidence.md`), collected in one place so they can be
checked directly rather than guessed at. See
`brand-ai-readiness-audit/skills/audit-orchestrator/references/
severity-rubric.md` ("Confidence in the underlying mechanism") for what the
label means and why it's separate from severity.

Each entry: the claim, where it lives, and what a real check would look
like.

---

## 1. Do assistants trust visible page text over conflicting JSON-LD?

- **Where:** `crawl-render-audit/scripts/checks/fact_explicitness.py`
  ("phantom facts" check) and its confidence note in
  `crawl-render-audit/references/confidence-notes.md` §4.
- **Claim:** when a JSON-LD price/phone value disagrees with (or is absent
  from) the page's visible text, an assistant answering from that page
  prefers the visible text.
- **Field check:** publish (or use a test fixture) a page with a
  deliberate JSON-LD/visible-text mismatch (e.g. JSON-LD price $10, visible
  text $12). Ask a live assistant with browsing/retrieval enabled what the
  price is. Repeat across 2-3 assistant products. Record which value each
  one repeats.

## 2. Do AI-assistant crawlers discover pages via sitemaps, or only by following links?

- **Where:** `crawl-render-audit/scripts/checks/orphaned_pages.py` and its
  confidence note in `crawl-render-audit/references/confidence-notes.md` §5.
- **Claim:** a page reachable only via the sitemap (no internal link points
  to it) is invisible to AI-assistant crawlers, because they discover pages
  by walking the link graph only.
- **Field check:** find or construct a real page that is sitemap-listed but
  has zero internal inlinks. Check whether it gets crawled/cited by
  assistants known to browse the live web (via their own crawler's server
  logs if you control the site, or by asking the assistant directly whether
  it can find/summarize the page).

## 3. What share of real-world AI-assistant fetchers execute JavaScript?

- **Where:** underlies the practical impact-sizing (not the core mechanism)
  of `crawl-render-audit/scripts/checks/render_gap.py` and
  `js_dependent_content.py`; noted in
  `crawl-render-audit/references/confidence-notes.md` §2 and §7.
- **Claim:** "most" AI-assistant fetchers do not execute JavaScript, so a
  JS-shell page is invisible to most of them. (The narrower claim — a
  non-executing fetcher cannot see JS-only content — is strong/structural
  and not in question here; only the *population size* claim is unverified.)
- **Field check:** this is a moving target as vendors update their crawling
  infrastructure. Check current public documentation for GPTBot,
  ClaudeBot/anthropic-ai, PerplexityBot, Google-Extended, etc. on whether
  they render JavaScript, and re-verify periodically rather than treating
  any single snapshot as permanent.

## 4. Which "AI assistant" fetchers actually honor `robots.txt`/`noindex`?

- **Where:** underlies the practical scope of
  `crawl-render-audit/scripts/checks/crawlability.py`; noted as a caveat in
  `crawl-render-audit/references/confidence-notes.md` §1. (The core claim —
  a *compliant* crawler cannot fetch a disallowed URL — is structural and
  not in question; only which real fetchers self-identify and comply is
  unverified.)
- **Claim:** the AI-assistant fetchers this audit cares about declare a
  robots-recognizable user-agent and honor `robots.txt` the way traditional
  search crawlers do.
- **Field check:** cross-reference the current published user-agent/robots
  policy for each major assistant vendor's crawler against what this
  project's `common/fetch.py` sends as its own user-agent, and note any gaps.

## 5. Does a static HTML scan actually predict a chat widget's runtime session persistence?

- **Where:** `engagement-audit/scripts/checks/chat_widget_persistence.py`
  (its own module docstring already discloses this limitation) and
  `engagement-audit/references/confidence-notes.md` §8.
- **Claim:** if the same session-identifying token (cookie name, localStorage
  key, or URL param) is referenced in the page's inline bootstrap script on
  every sampled page, the widget's conversation actually survives navigation
  in a real browser session.
- **Field check:** open a real page with the widget in a browser, start a
  conversation, navigate to a second page carrying the same widget, and
  confirm whether the conversation is still there. Compare against what the
  static scan predicted.

## 6. Do assistants compare a page's declared modification date against their training cutoff?

- **Where:** `freshness-corroboration/scripts/checks/modification_signals.py`
  and `freshness-corroboration/references/confidence-notes.md` §1.
- **Claim:** "an assistant cannot tell whether a freshly fetched page is
  newer than what it already remembers" when no `dateModified`/`lastmod`
  signal exists — implying that when the signal *does* exist, the assistant
  uses it to prefer the fresher fact.
- **Field check:** construct two page versions of the same fact (old and
  new) with an explicit, current `dateModified`, and see whether a live
  assistant with browsing enabled actually prefers the fresher one when it
  conflicts with its training knowledge.
- **Related, not a confidence question:** this check's own implementation
  only evaluates JSON-LD `dateModified`/`datePublished` and sitemap
  `<lastmod>` — it does not evaluate the HTTP `Last-Modified` header despite
  the skill's `SKILL.md` describing three signals "in order of trust." Worth
  fixing as a code/doc consistency issue independent of this verification.

## 7. Which modification signal does an assistant prefer when the three disagree?

- **Where:** `freshness-corroboration/scripts/checks/fact_freshness_delta.py`
  and `freshness-corroboration/references/confidence-notes.md` §3. (The
  measurement itself — that the signals diverge by N days — is strong/
  structural and not in question; only which signal, if any, an assistant
  actually trusts is unverified.)
- **Claim:** "an assistant citing the stale signal repeats a superseded
  'last updated' claim" — implying assistants sometimes pick the wrong one
  of the three.
- **Field check:** construct a page where HTTP `Last-Modified`, JSON-LD
  `dateModified`, and sitemap `<lastmod>` deliberately disagree by more than
  180 days, and see which one (if any) a live assistant surfaces when asked
  "when was this last updated."

## 8. Do assistants weight `hreflang` when deciding which regional page to cite?

- **Where:** `recommendations.py`'s hreflang recommendation and
  `audit-orchestrator/references/recommendation-confidence.md` §5.
- **Claim:** an assistant "weighted by the user's inferred geography" will
  cite a regional store's page over the brand's own authoritative page
  absent `hreflang` alternates. (Google Search's own use of `hreflang` for
  regional targeting is well documented and not in question here — only the
  AI-assistant-specific claim is unverified.)
- **Field check:** for a brand with both a global and regional site (with and
  without `hreflang`), ask a geography-aware assistant a query where the
  regional vs. global answer would differ, from different simulated
  locations, and see whether the presence/absence of `hreflang` changes
  which page it cites.

## 9. What is Google's current `FAQPage` rich-result eligibility policy?

- **Where:** supporting context for `recommendations.py`'s FAQPage
  recommendation and `audit-orchestrator/references/
  recommendation-confidence.md` §3. This is a factual anchor, not a check.
- **Claim (as drafted, needs confirmation before being relied on):** Google
  narrowed `FAQPage` rich-result display eligibility in search significantly
  a few years ago, which weakens the search-engine-analogy case for this
  recommendation.
- **Field check:** confirm the current policy directly against Google
  Search Central's structured-data documentation rather than relying on the
  recollection in `recommendation-confidence.md` — the exact scope/date of
  that policy change was not independently verified before writing that note.
