# Round-2 Appendix → check coverage

The brief's appendix describes *how these systems behave* and leaves the checks
to the solver. This maps each concept to the concrete checks that implement it,
so coverage can be audited rather than taken on trust. Skill names are
abbreviated: **CRA** = crawl-render-audit, **FC** = freshness-corroboration,
**EA** = engagement-audit, **AO** = audit-orchestrator.

---

## A. Three things must succeed in order: let in → read → extract

The appendix's central model, and the spine of the whole marketplace. Each stage
is a distinct failure mode with its own checks, and the severity rubric ranks an
earlier failure above a later one because a page that is never reached cannot be
read.

| stage | checks |
|---|---|
| **Let in** | CRA `crawlability`: robots disallow (site-wide `critical`), AI answer-engine crawler directives (16 tokens; `critical` when all five citation-critical agents are blocked), `noindex`, origin refuses non-browser clients (WAF/edge), bot-protection challenge served instead of content, canonical drift |
| **Read** | CRA `render_gap` (dual-signal ratio + word-count), CRA `js_dependent_content` (`--render` only, raw vs rendered diff) |
| **Extract** | CRA `structured_data` (absent / invalid / no entity / **template missing its schema type**), CRA `fact_explicitness` (phantom facts declared in JSON-LD but absent from visible text; image-heavy pages) |

## B. What gets picked as a source: easy to reach, read, and quote

Same three checks as A, plus the discovery surface: CRA `sitemap_health`
(missing sitemap, sparse `lastmod`, parse errors, dead entries) and CRA
`orphaned_pages` (pages no internal link reaches, verified against the link
graph rather than crawl depth alone).

**Measured, not assumed:** `research/findings.md` Finding 3 shows Gemini citing
via `#:~:text=` scroll-to-text fragments anchored to exact visible strings —
direct evidence that a quotable fact must exist as literal rendered text.

## C. A page complete to a person is not always complete to a machine

CRA `render_gap` and `js_dependent_content` cover content assembled after load.
CRA `fact_explicitness` covers facts locked in non-textual form. The dual-signal
render-gap rule exists because `text_to_code_ratio` alone false-positived on
every Shopify/Next.js/Nuxt site in the corpus (Finding, §4.2).

## D. Agreement across the web, and mistaken identity

| concern | checks |
|---|---|
| independent corroboration | FC `external_corroboration` — dependency-injected, no adapter ships, so the default audit stays deterministic and emits an `info` finding stating off-page corroboration was **not** assessed rather than letting the gap hide in coverage |
| identity declared machine-readably | FC `entity_identity`: no `Organization`/`LocalBusiness` entity (`high`); entity present but no `sameAs` to Wikipedia/Wikidata/LinkedIn/Crunchbase/official social (`medium`) |
| freshness of the claim | FC `modification_signals`, FC `fact_freshness_delta` |

**Measured:** Finding 5 — entity collision is driven by *name proximity to
another company*, not by the brand name being an ordinary dictionary word.
"What is Bonsai?" resolved cleanly for 3/3 assistants; "Tell me about Wiz"
made ChatGPT Search answer entirely about **Wix**.

## E. Personalization and prior context

**No site-side check, deliberately.** This describes variation inside the
assistant — same question, different answer per user — which nothing in a
website's HTML can influence or reveal.

It is not ignored, though: it is the single most consequential finding in the
research. Finding 11 measured it directly — across 30 assistant pairs asked the
*identical* query, mean citation overlap is **0.073**, half the pairs share
**zero** domains, and **89%** of citations came from exactly one assistant. That
is why no severity in this marketplace is tuned to correlate with citation, and
why `audit-orchestrator/SKILL.md` states plainly that no finding predicts it.

## F. Why machines drop content from emails

**Out of scope, and stated rather than quietly skipped.** The marketplace audits
a website given a URL; it has no mailbox, no message, and no authenticated
access — and the brief's §2 scopes detection to the two halves of the Round-2
problem (off-site discoverability, on-site engagement), neither of which is
email.

The *principle* underneath F — substance must exist as readable text rather than
being carried by something a summarizer cannot read, or buried in low-value
filler — is the same principle as C, and is covered site-side by
`fact_explicitness` (image-heavy pages carrying little text) and `render_gap`.

---

## On-site engagement (brief §2, second half)

Not an appendix concept, but the other half of what the marketplace must detect.
EA covers the visitor an assistant deep-links mid-journey: `orientation`
(missing `h1`, duplicate titles, no breadcrumbs), `navigation_depth`,
`dead_ends`, `next_steps`, `interstitial_gate` (with consent banners classified
separately so a legally-required notice is never told to remove itself),
`no_site_search`, `search_state_persistence`, `chat_widget_persistence`,
`visible_wayfinding`, `content_end_orphaning`.

## Beyond-defect recommendations (brief §2)

AO `recommendations.py` emits proactive improvements where **no** defect was
found, each gated on the absence of the corresponding failure so it can never
fire as consolation for a broken check: `AggregateRating` once `Product` markup
exists, `ContactPoint` on a declared `Organization`, `FAQPage`, an `/llms.txt`,
and `hreflang` for English-only SSR sites.
