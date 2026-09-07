# Confidence notes: crawl-render-audit

Applies the four-tier confidence framework from
`../../audit-orchestrator/references/severity-rubric.md` ("Confidence in the
underlying mechanism") to every check in this skill's `SKILL.md` Procedure
section. Numbering matches that section exactly. This label is separate from
severity and changes nothing about whether or how a check fires — see the
rubric for why the two axes are kept apart.

---

## 1. `crawlability`

- **critical — seed disallowed by `robots.txt`: strong evidence.** A
  compliant crawler does not issue the request for a disallowed URL at all —
  the block happens before any fetch, not after. This is the textbook case
  the confidence framework is built around: the page is structurally
  unreachable to a rule-following client, not merely less likely to be
  fetched. Caveat, not a confidence downgrade: which real-world "AI
  assistant" fetchers actually declare a robots-recognizable user-agent and
  honor the file is a separate, evolving question — see
  `/audit-plan/needs-verification.md`.
- **high — `meta robots noindex`: moderate evidence.** Honoring `noindex` is
  documented, standard practice for every major search engine and the
  AI-crawler user-agents that publish a policy (e.g. GPTBot), but it is
  voluntary compliance by the consumer, not something the protocol enforces
  the way a robots.txt block is. The page is still fetched; only display/
  indexing is (usually) suppressed.
- **medium — template-majority missing `<link rel=canonical>`: moderate
  evidence.** Google's own documentation calls canonical a *hint*, not a
  directive. Widely honored, not guaranteed.
- **medium — canonical points elsewhere: moderate evidence.** Same reasoning
  as the line above.

## 2. `render_gap`

- **all tiers — thin/near-empty raw HTML: strong evidence.** A consumer that
  does not execute JavaScript reads only the raw HTTP response body. If the
  meaningful text is absent from that response, it is absent to that
  consumer — a parsing fact, not a convention that can be selectively
  honored. The dual-signal threshold (ratio *and* word count) was calibrated
  against `research/measurements.csv` specifically to avoid false-positiving
  on SSR-with-heavy-JS sites, but the underlying mechanism claim itself does
  not depend on that calibration being perfect.
- Separate, real uncertainty this label does not cover: what *share* of
  real-world AI-assistant fetchers actually skip JS execution (the
  population this check's severity assumes is "most of them") is an
  empirical, evolving fact this project has not measured — see
  `/audit-plan/needs-verification.md`.

## 3. `structured_data`

- **high — no structured data anywhere: weak/contested evidence.** Well
  documented for how Google Search/Shopping *rich results* consume
  schema.org markup. No major AI-assistant vendor (OpenAI, Anthropic,
  Google, Perplexity) publishes whether, or how much, its retrieval or
  generation pipeline weighs JSON-LD versus plain visible prose when
  answering a user. The recommendation is popular, repeated advice extended
  from search-engine behavior by analogy.
- **high — invalid JSON-LD discarded: strong evidence.** A JSON-LD block
  that fails to parse cannot be partially consumed by a spec-compliant JSON
  parser — it either parses cleanly and is usable, or it errors and the
  whole block is dropped. This is a language-specification fact.
- **medium — no `Organization`/`LocalBusiness` entity anywhere: weak/
  contested evidence.** Same reasoning as the "no structured data" line —
  entity-markup-helps-identity-resolution is well documented for Google's
  Knowledge Graph, unconfirmed for generic AI assistants.

## 4. `fact_explicitness`

- **medium — "phantom facts" (JSON-LD price/phone absent from visible text):
  UNVERIFIED — needs field check.** The check's own `suggested_action`
  asserts "assistants weight visible text over markup" when the two
  disagree. No assistant vendor documents this conflict-resolution behavior.
  This is exactly the shape of claim the field-check bucket exists for: feed
  a live assistant a page with a deliberate JSON-LD/visible-text mismatch
  and observe which value it repeats, rather than assuming a direction.
- **medium — image-heavy pages, facts in pixels: strong evidence,** with one
  caveat. A crawler that does not run OCR cannot extract text from raster
  image data — that is definitionally what OCR is for, and the check's own
  finding text is already correctly conditional ("a crawler that does not
  run OCR"). The caveat: some current multimodal assistants *can* read
  images directly, and the finding text does not currently flag that
  exception.

## 5. `orphaned_pages`

- **medium — sitemap-fill-only pages, "AI assistants that discover pages by
  walking internal links will never surface these": UNVERIFIED — needs
  field check.** This assumes an AI-assistant crawler relies exclusively on
  link-following and does not also consume the sitemap as an independent
  discovery channel. Major search-engine crawlers are documented to use
  sitemaps directly; whether specific AI-assistant fetchers do the same is
  not publicly documented per vendor, and if they do, this claim overstates
  the actual risk for an orphaned-but-sitemapped page.

## 6. `sitemap_health`

- **high — no sitemap found, "crawlers fall back to link-graph discovery...
  cannot prioritise updates": moderate evidence.** The loss of the sitemap
  channel itself is a certainty (there is no file to consult). Whether that
  specifically causes an assistant to *miss* any given page depends on what
  other discovery channels it has (backlinks, prior crawls, direct links) —
  real effect, size not guaranteed.
- **medium — sparse `<lastmod>` coverage, "crawlers cannot tell which pages
  have changed": moderate evidence.** True for a consumer relying on this
  specific signal; overstated as written, since HTTP `Last-Modified` and
  other freshness signals (checked separately by `fact_freshness_delta` in
  `freshness-corroboration`) can still exist on the same pages.
- **medium — sitemap parse errors, "partial data reaches consumers":
  moderate evidence.** True for lenient/permissive sitemap parsers — which
  is what this project's own `common/sitemap.py` demonstrably is (it returns
  partial entries alongside recorded errors rather than failing the whole
  document). Whether every real-world consumer's parser behaves the same way
  (strict vs. lenient) is not verified here.
- **medium — dead sitemap entries (4xx spot-check): moderate evidence,**
  with a split worth noting. Wasted crawl budget on a 404'd URL is a
  structural certainty (the request happens and returns nothing). Whether a
  crawler additionally *"treats the sitemap as unreliable"* as a result, as
  the finding's evidence text says, is a heuristic about crawler
  trust-scoring not documented for any specific vendor.

## 7. `js_dependent_content`

- **high (site-wide) and medium (per-template) — JS-dependent content: strong
  evidence.** Same structural reasoning as `render_gap` #2 above — a
  non-executing consumer reads the raw response only. This check has an
  additional advantage: for any specific site actually audited with
  `--render`, the raw-vs-rendered delta is measured directly on that site's
  real pages, not inferred from a general ratio threshold.
