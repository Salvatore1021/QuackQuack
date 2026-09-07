# brand-ai-readiness-audit

An Agent Skill Marketplace that audits any website for the two problems the
Adobe University Hackathon 2026 Round-2 brief identified: **AI discoverability**
(does the brand get found and cited by AI assistants?) and **on-site
engagement** (do visitors who arrive from those assistants actually stay?).

Given a URL, the marketplace's entrypoint skill emits a single schema-valid
audit report containing every problem found — with evidence and severity —
plus prioritised fixes and proactive recommendations that go beyond the
detected defects.

Recommend-only by design. No skill in this marketplace ever modifies the
audited site; every request is `GET`-only, size-capped, robots-gated, and
budget-bounded.

## Marketplace layout

```
brand-ai-readiness-audit/
├── marketplace.json                       # manifest: skills + entrypoint
├── README.md                              # this file
├── requirements.txt                       # runtime deps (requests, bs4)
├── requirements-dev.txt                   # dev-only (jsonschema)
├── common/                                # shared engine (fetch/parse/crawl/…)
├── research/                              # field-research corpus + notes
├── tests/fixtures/                        # 22 real-site HTML snapshots by condition
└── skills/
    ├── audit-orchestrator/       ★ ENTRYPOINT
    │   ├── SKILL.md
    │   ├── scripts/run.py                 # the CLI
    │   ├── scripts/recommendations.py     # proactive-recommendations generator
    │   └── references/report-schema.json  # authoritative JSON Schema
    │   └── references/severity-rubric.md  # tier definitions
    ├── crawl-render-audit/
    │   ├── SKILL.md
    │   └── scripts/checks/                # 5 detectors
    ├── freshness-corroboration/
    │   ├── SKILL.md
    │   ├── scripts/checks/                # 3 detectors + 1 opt-in (+1 documented skip)
    │   └── references/external-corroboration.md
    └── engagement-audit/
        ├── SKILL.md
        ├── scripts/checks/                # 10 detectors
        └── references/cross-skill-render-gap.md
```

## What each skill does

### `audit-orchestrator` — ENTRYPOINT
The single skill an invoking agent calls. Normalises the URL, runs one shared
robots-aware crawl (breadth-first, sitemap-widened, budget-bounded), dispatches
the three detector skills against that one crawl, deduplicates and renumbers
findings, generates proactive recommendations, and emits the final `Report`.

If the crawl fetches zero pages (dead domain, robots block, redirect failure),
the orchestrator emits a single critical *"Audit could not run"* finding with
the correct diagnosis and records every detector as skipped in
`coverage.checks_skipped` — never fabricates negative findings from an empty
crawl.

### `crawl-render-audit` — seven detectors, off-site discoverability
| Check | What it catches | Severity |
|---|---|---|
| `crawlability` | robots block on seed / `noindex` / missing or drifted canonical | critical → medium |
| `render_gap` | raw HTML is an empty shell — dual-signal (ratio + word_count) calibrated against a 22-site corpus | critical → medium |
| `structured_data` | site-wide absence, invalid JSON-LD, no Organization anywhere | high → medium |
| `fact_explicitness` | prices/phones declared in JSON-LD but not visible; image-heavy low-text pages | medium |
| `orphaned_pages` | template-majority pages reachable only via sitemap, not link graph | medium |
| `sitemap_health` | no sitemap, sparse `<lastmod>`, parse errors, 404s in sitemap (spot-checked) | high → medium |
| `js_dependent_content` | **`--render` only**: raw HTML thin but rendered rich (JS-hidden content) | high |

### `freshness-corroboration` — three detectors, one opt-in, one honest skip
| Check | What it catches | Severity |
|---|---|---|
| `modification_signals` | no `<lastmod>` / no JSON-LD `dateModified` anywhere; newest > 365 days | high → medium |
| `entity_identity` | no Organization JSON-LD anywhere; entity present but no `sameAs` | high → medium |
| `fact_freshness_delta` | HTTP `Last-Modified`, JSON-LD `dateModified`, sitemap `<lastmod>` on the same URL diverge by > 180 days on a page-majority | medium |
| `external_corroboration` | **Opt-in, dependency-injected** — no independent third-party source mentions the brand at all; or declared `sameAs` domains don't overlap with what actually surfaces. Off by default (no `search_fn` supplied → recorded skipped); the marketplace ships no SERP vendor dependency, so the default audit stays deterministic. See `skills/freshness-corroboration/references/external-corroboration.md`. | high → medium |
| `superseded_claims_corroboration` | **Skipped, out of scope** — needs live queries against ChatGPT / Perplexity / Gemini specifically. Recorded in `coverage.checks_skipped` with the human protocol at `research/tier_b_c_queries.md`. Never faked. |

### `engagement-audit` — ten detectors, on-site engagement
| Check | What it catches | Severity |
|---|---|---|
| `orientation` | majority-missing `<h1>`, duplicate `<title>`s, no `BreadcrumbList` | medium → low |
| `navigation_depth` | template only reachable at click depth ≥ 3 from home | medium |
| `dead_ends` | template-majority of pages ships < 5 internal links | medium |
| `next_steps` | template has zero pages with a CTA anchor (buy/shop/book/…) | medium |
| `interstitial_gate` | non-consent blocking overlay (email capture, app nag, sign-up wall) before content renders | high → medium |
| `consent-banner-blocking` | cookie/consent/age-verification overlay — friction/scroll-lock only, never told to remove itself | medium → low |
| `no_site_search` | no search entry point anywhere, once known inventory exceeds ~50 URLs | medium |
| `search_state_persistence` | search widget exists but never encodes its query in a GET URL | medium |
| `chat_widget_persistence` | embedded chat widget with no session token persisted across pages | medium |
| `visible_wayfinding` | no *visible* breadcrumb trail on deep pages (independent of JSON-LD); defers to an open render-gap finding instead of duplicating it | medium / info |
| `content_end_orphaning` | long-form template with no related/next-content links after the article; same render-gap deferral | medium / info |

`visible_wayfinding` and `content_end_orphaning` consult
`common/render_gap.py` to avoid duplicating a `crawl-render-audit`
render-gap finding for the same template — see
`skills/engagement-audit/references/cross-skill-render-gap.md`.

## How the entrypoint composes them

1. **One shared crawl.** The orchestrator's `audit()` builds a single `Budget`,
   `Fetcher`, and `Crawler`; runs `fetch_sitemaps()` and `Crawler.crawl()` once;
   and passes the resulting `CrawlResult` and `SitemapResult` to every skill.
   Three separate crawls would triple the budget for identical data.
2. **In-process dispatch.** Each skill exposes `run_checks(crawl_result,
   sitemap, fetcher, counter_start)`. The orchestrator calls all three in a
   fixed order, extending its findings list from each return.
3. **Dedupe on `(source_skill, title)`.** Two skills coincidentally emitting
   the same title collapse to one; two per-template findings from the same
   skill stay separate (their `affected_urls` differ).
4. **Renumber `F-001 … F-NNN`.** Assigned after dedup so ids are contiguous and
   deterministic — same evidence in, byte-identical JSON out (modulo the
   `audited_at` timestamp).
5. **Proactive recommendations** (`scripts/recommendations.py`). Fire only when
   the corresponding defect is *not* in findings — never as consolation for a
   check that already failed. Current recommendations: `AggregateRating` on
   `Product`, `ContactPoint` on `Organization`, `FAQPage` markup, `llms.txt`,
   `hreflang` alternates.
6. **Coverage block.** Every check name that ran is listed in `checks_run`;
   every check that did not run has a reason in `checks_skipped`. A silent
   omission would let a reader mistake absence for a clean result.

## How to run

```bash
# From the parent directory of brand-ai-readiness-audit/
python brand-ai-readiness-audit/skills/audit-orchestrator/scripts/run.py <url> [flags]
```

**Flags** (all optional):
| flag | default | purpose |
|---|---|---|
| `--max-pages N` | `20` | Cap on pages fetched in the shared crawl |
| `--total-seconds S` | `210` | Whole-audit wall-clock budget (hard cap 300) |
| `--out PATH` | *(stdout)* | Write the report JSON to a file; parent dirs auto-created |
| `--render` | *(off)* | After the raw crawl, re-fetch every page with headless Playwright so JS-assembled content becomes visible. Enables the `js_dependent_content` check. Requires `pip install playwright && python -m playwright install chromium`. Fails with a helpful message if Playwright is missing. |

**Examples:**
```bash
# Bare hostname works — auto-normalised to https://
python brand-ai-readiness-audit/skills/audit-orchestrator/scripts/run.py baccabucci.com \
    --out reports/baccabucci.json

# Fully specified budget
python brand-ai-readiness-audit/skills/audit-orchestrator/scripts/run.py \
    https://freshbakedgoodness.com --max-pages 15 --total-seconds 90 \
    --out reports/fbg.json
```

**Requirements:** Python 3.10+, `pip install -r requirements.txt`
(installs `requests` and `beautifulsoup4`). No network capability beyond
outbound HTTP; no authentication; no state persisted between runs.

## Report shape

Reports validate against
`skills/audit-orchestrator/references/report-schema.json`. Minimum shape (all
fields shown are required by the schema; optional fields are additive):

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
      "title": "Site-wide crawl block in robots.txt",
      "severity": "critical",
      "evidence": "robots.txt line 3 reads 'Disallow: /' for User-agent: *.",
      "suggested_action": {
        "summary": "Remove the site-wide Disallow rule.",
        "priority": "critical"
      },
      "category": "discoverability",
      "source_skill": "crawl-render-audit"
    }
  ],
  "proactive_recommendations": [ /* Recommendation objects, no severity field */ ],
  "coverage": {
    "checks_run": [ /* every check name */ ],
    "checks_skipped": [ { "check": "…", "reason": "…" } ],
    "pages_fetched": 15,
    "robots_disallowed_paths": 0,
    "elapsed_seconds": 20.1
  }
}
```

See `skills/audit-orchestrator/references/severity-rubric.md` for how severity
is assigned and how it maps to `suggested_action.priority`.

## Field research (why the thresholds are the thresholds)

The Round-3 brief asks solvers to learn from the wild. `research/` documents
that work:

- `candidate_urls.txt` — 22 URLs across e-commerce / SaaS / local biz / content
  discovered via web search (Method 2), not memorised.
- `triage_results.csv` — every candidate labelled into a condition bucket by
  running the engine's own measurements over it (`triage_candidates.py` in the
  repo root).
- `measurements.csv` — the full measurement pass on the promoted corpus,
  captured through the same `Fetcher` the audit uses at runtime (so raw HTML
  is byte-identical to what the engine actually sees).
- `tier_a_queries.md`, `tier_b_c_queries.md` — the assistant-vs-Google query
  pairing protocol for the corroboration research a human still has to run.
- `tier_a_log.csv`, `tier_b_log.csv`, `tier_c_log.csv` — where that human
  logs actual results: one row per (query, assistant) for Tier A, one row
  per (brand, question, assistant) for Tier B and C.

The load-bearing finding: **`text_to_code_ratio` alone is not diagnostic for
render-gap**. The SSR-with-heavy-JS band (Shopify, Next.js, Nuxt, Angular)
overlaps the true-shell band from 0.008 to 0.011. `render_gap.py` requires
`word_count` to fire alongside the ratio for exactly this reason. On the 14
SSR-with-valid-JSON-LD URLs in the corpus this produces zero false positives.

## Guardrails (contest-mandated)

| Requirement | Enforcement |
|---|---|
| Recommend-only | `common/fetch.py` is `GET`-only; no other HTTP verb reachable |
| Respect `robots.txt` | Parsed once per origin, consulted before every request **and** at every redirect hop |
| No rate abuse | Per-origin politeness delay, raised to the site's own `Crawl-delay` when longer |
| Bounded | Response bodies size-capped; whole-audit wall-clock cap (default 210s, hard 300s) |
| Deterministic | Sorted, deduplicated outputs; no randomness anywhere |
| Portable | Only two runtime deps (`requests`, `beautifulsoup4`); no external service required |

## License

MIT. See `marketplace.json` for the license field on each skill.
