---
name: crawl-render-audit
description: Detects why a crawler cannot reach, read, or extract facts from a
  site — robots and canonical rules, JS-render gaps, missing or invalid
  structured data, and facts that are never stated in plain extractable text.
  Called by the audit-orchestrator entrypoint against a shared CrawlResult; can
  also run standalone against a URL. All findings carry evidence and severity;
  none modify the site.
license: MIT
allowed-tools:
  - bash    # invokes python scripts/run.py <url> for standalone use
---

# crawl-render-audit

Covers the first two funnel stages assistants care about: **reach** (can the
crawler get to the page?) and **read** (can it extract the facts once there?).
Off-site discoverability failures usually surface here.

## When to use

- The audit-orchestrator dispatches this skill against every audit's shared
  crawl.
- A caller wants a standalone crawlability / structured-data audit and does
  not need engagement or freshness signals.

## Inputs

- **`crawl_result`** (`common.link_crawler.CrawlResult`) — the shared crawl.
- **`sitemap`** (`common.sitemap.SitemapResult`) — sitemaps fetched during the
  same run.
- **`fetcher`** (`common.fetch.Fetcher`) — used for robots-policy lookups on
  origins already visited during the crawl.
- **`counter_start`** (int, default 1) — first F-id to assign, so the
  orchestrator can chain ids across skills.
- Standalone form: `python scripts/run.py <url>` runs a self-contained audit.

## Procedure

Seven checks run in a fixed order over the shared crawl. Each returns a list of
`Finding` objects and the next counter value.

1. **`crawlability`** (`scripts/checks/crawlability.py`)
   - **critical** — seed URL disallowed by `robots.txt`.
   - **critical** — robots.txt allows the generic crawler but disallows *every*
     citation-critical agent (GPTBot, OAI-SearchBot, ClaudeBot, PerplexityBot,
     Google-Extended). The site can rank in conventional search while being
     absent from every index assistants cite from.
   - **high** — some, but not all, citation-critical agents are blocked; the
     finding names which ones, because it is those specific assistants that
     cannot cite the site.
   - **low** — only secondary agents (CCBot, Bytespider, Amazonbot, cohere-ai,
     YouBot and similar) are blocked. Deliberately *not* `high`: a screen of
     all 266 domains in the Tier A corpus (`research/access_screen.csv`) found
     20.7% of domains an assistant **actually cited** carry a block like this,
     against 18.5% of ignored ones. It demonstrably does not prevent citation,
     so scoring it higher would raise a false alarm on one healthy site in five.
   - 16 AI crawler tokens are checked in total (see `AI_CRAWLER_AGENTS`).
     Suppressed entirely when robots blocks the generic crawler too, because the
     site-wide critical above already covers that, and reported as
     INSUFFICIENT_EVIDENCE when robots.txt could not be read.
   - **high** — the origin refuses this crawler (401/403/429) on URLs a
     mainstream desktop browser User-Agent is served normally. robots.txt
     states a policy; an edge WAF decides what is actually served, and the two
     can disagree silently. The comparison uses a generic browser string, never
     an impersonated crawler name: services that allowlist *verified* bots by IP
     and reverse DNS would refuse a spoofed "GPTBot" precisely because it is
     spoofed, which would make the finding a false positive.
   - **high** — pages carry `meta robots="noindex"`.
   - **medium** — a template majority ships no `<link rel=canonical>`.
   - **medium** — canonical points to a structurally different URL (path or host
     drift, ignoring trivial trailing-slash normalisation).

2. **`render_gap`** (`scripts/checks/render_gap.py`) — dual-signal calibrated
   in the field research corpus (`research/measurements.csv`):
   - **critical**  — every template has `ratio<0.005 AND word_count<500` in a
     page-majority (site-wide shell).
   - **high**       — one template meets that bar.
   - **medium**    — one template meets `ratio<0.02 AND word_count<500`
     (borderline hydration).
   - Rationale: the SSR-with-heavy-JS band (Shopify, Next.js, Nuxt, Angular)
     overlaps the true-shell band on `text_to_code_ratio` alone, so both signals
     must fire.

3. **`structured_data`** (`scripts/checks/structured_data.py`)
   - **high** — no JSON-LD / microdata / OpenGraph anywhere.
   - **high** — one or more pages ship JSON-LD that fails to parse (worse than
     absent — consumers discard the whole block).
   - **medium** — no `Organization` / `LocalBusiness` / `Corporation` /
     `Store` / `OnlineStore` / `Restaurant` type declared anywhere.
   - **high** — a **product or article template** carries no `Product` /
     `Offer` (resp. `Article` / `BlogPosting`) markup on any sampled page.
     The three conditions above are site-wide and pass as soon as one page
     anywhere has markup, so a site whose homepage declares an
     `Organization` while every product page ships nothing read as healthy.
     Only templates whose URL path names them a product or article surface
     are checked, so no type is demanded of a template nobody can say
     needs one.

4. **`fact_explicitness`** (`scripts/checks/fact_explicitness.py`)
   - **medium** — "phantom facts": `Offer.price`, `Product.offers.price`, or
     `Organization.telephone` declared in JSON-LD but never appearing in the
     page's visible text.
   - **medium** — image-heavy pages (`image_count >= 5` and `word_count < 200`)
     where facts likely live in pixels a crawler cannot OCR.

5. **`orphaned_pages`** (`scripts/checks/orphaned_pages.py`)
   - **medium** — a template-majority of sampled pages was reached only via
     sitemap fill, never by walking internal links. AI assistants that
     discover pages by walking the link graph never surface these.

6. **`sitemap_health`** (`scripts/checks/sitemap_health.py`)
   - **high** — no sitemap discovered at any conventional location or in
     robots.txt.
   - **medium** — sitemap present but `<lastmod>` coverage < 50%.
   - **medium** — sitemap fetched but parse errors surfaced.
   - **medium** — spot-check of up to 5 sitemap URLs returns 4xx on ≥ 40%
     (dead entries in the sitemap).

7. **`js_dependent_content`** (`scripts/checks/js_dependent_content.py`)
   - **high** — **only fires in `--render` mode.** A page-majority of URLs
     has raw HTML word_count < 300 but a rendered word_count ≥ 5x the raw.
     Content is assembled client-side; every non-JS-executing crawler sees a
     shell. Distinct from `render_gap` because it uses the Playwright pass
     as ground truth rather than raw-only heuristics.

## Output

A list of `Finding` objects (see `../audit-orchestrator/references/report-schema.json`
for the shape). Standalone `run.py` emits a full `Report` with a `coverage`
block listing every check that ran.

`render_gap` and `js_dependent_content` findings are also read by
`engagement-audit`'s `visible_wayfinding` and `content_end_orphaning` checks,
which defer to them instead of raising a duplicate finding when a template's
raw HTML is already a known JS shell — see
`references/cross-skill-render-gap.md` for the exact title contract this
depends on.

See `references/confidence-notes.md` for how sure we are that fixing each of
the above actually produces the claimed benefit (separate from severity) —
several checks above rest on a structurally guaranteed mechanism, others on
advice extended to AI assistants by analogy that no vendor has confirmed.

## Field evidence

Every threshold and severity above is calibrated against live field research,
not extended from SEO folklore. The full write-up — the 8.0% rank/citation
overlap, the paired controls, the AI-crawler prevalence screen across 266
domains, and the hypotheses that were tested and **refuted** — is in
[`references/field-evidence.md`](references/field-evidence.md) and
`research/findings.md`.

## Guardrails

Same as the marketplace: `GET`-only, per-hop robots enforcement, size-capped
responses, shared budget. This skill introduces no new network capability.
