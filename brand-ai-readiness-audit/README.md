# brand-ai-readiness-audit

An Agent Skill Marketplace that audits any website for the two problems the
Adobe University Hackathon 2026 Round-3 brief identifies: **AI discoverability**
(does the brand get found and cited by AI assistants?) and **on-site
engagement** (do visitors who arrive from those assistants stay?).

Point the entrypoint skill at a URL and it emits one schema-valid JSON report:
every problem found with evidence and a severity, a prioritised suggested action
for each, plus proactive recommendations that fire where no defect was detected.

**Recommend-only by design.** No skill ever modifies the audited site. Every
request is `GET`-only, size-capped, robots-gated and budget-bounded.

```bash
cd brand-ai-readiness-audit
pip install -r requirements.txt
python skills/audit-orchestrator/scripts/run.py hellobonsai.com
```

---

## What makes this different

Most AI-readiness tooling asserts a causal story — *"do these ten things and
assistants will cite you"* — that nobody has tested. This marketplace was built
the other way round: **every claim it makes was measured, and the ones that
failed were removed.**

**1. The research is real, primary, and reproducible.** Four assistant-query
studies (`tier_a`–`tier_d`), a 266-domain access screen, a 29-page calibration
corpus and two controlled cohorts — all raw data in `research/`, all statistics
recomputable from the CSVs. 14 findings written up in
[`research/findings.md`](research/findings.md).

**2. It reports what it disproved, not just what it found.** Four plausible,
attractive hypotheses were tested and **refuted** — content density, first-party
self-promotion, content-end orphaning as a citation signal, and "authority
drives citation" (which turned out to be an artefact of how the corpus was
built). Each refutation prevented a check that would have produced false
positives on unseen sites. That is stated in §4.3 rather than buried.

**3. It knows the limit of its own evidence — and says so in the report.**
Measured: across 30 assistant pairs asked the *identical* query, mean citation
overlap is **0.073**, and **89%** of citations came from exactly one assistant.
So no severity here is tuned to correlate with citation, and the entrypoint's
`SKILL.md` states plainly that no finding predicts it. A tool that claimed
otherwise would be fitting to a label that disagrees with itself half the time.

**4. Most of the engineering effort went into false positives, not features.**
Six defects were found by auditing the tool's *own* 47 reports — checks firing
on 100% of sites, checks that could never fire at all, and a crawler silently
reading 6 pages of a 1,050-page site. Details in §4.5. The rubric asks for
"few false positives"; this is the evidence that was taken seriously.

### It helps whether or not the brand is cited today

The checks do not ask *"are you cited?"* — they ask **"can a machine reach,
read, and extract facts from this page?"** Those are mechanical preconditions.
Failing one is a reason an assistant *cannot* use the page; passing them all
removes the excuses, whatever the retrieval layer then decides.

So the report is useful in both directions:

- **Not currently cited** — it names the concrete barriers: a robots rule that
  blocks GPTBot and ClaudeBot by name, a WAF returning 403 to every non-browser
  client, a bot-protection challenge served instead of content, a product
  template with no `Product` markup, a render gap that leaves the price
  invisible to a non-JS crawler.
- **Already cited** — it finds the same class of defect before it costs
  anything, plus proactive `Opportunities` that strengthen the ground the
  citation stands on: `AggregateRating` once `Product` exists, `sameAs` for
  entity corroboration, `FAQPage`, an `/llms.txt`, `hreflang`.

Both worked examples came from live sites. A brand cited by two assistants was
still serving every crawler a Cloudflare challenge instead of its content; a
major pet-food brand cited by two assistants had five product templates with no
`Product` markup at all. Being cited today is not evidence that nothing is
wrong.

---

## 1. What the marketplace contains

```
brand-ai-readiness-audit/          <- zip this
├── marketplace.json               manifest: 4 skills, exactly one entrypoint
├── README.md                      this file
├── requirements.txt               runtime deps (requests, beautifulsoup4)
├── requirements-dev.txt           dev-only (pytest, jsonschema)
├── common/                        shared engine used by every skill
├── skills/
│   ├── audit-orchestrator/    ★   ENTRYPOINT
│   ├── crawl-render-audit/        reach + read failures
│   ├── freshness-corroboration/   stale / uncorroborated / ambiguous identity
│   └── engagement-audit/          on-site engagement after an assistant lands a visitor
├── research/                      the field research, raw data and synthesis
├── docs/                          Appendix A-F coverage map, unverified claims, design notes
└── tests/                         70 unit tests + a 49-check verification suite
```

### The four skills and why the work is split this way

The decomposition follows the **funnel a page must survive to be cited**, not
arbitrary code boundaries. Each skill owns one stage, so a finding's source
skill tells you immediately which stage failed.

| skill | owns | checks |
|---|---|---|
| **`audit-orchestrator`** ★ | one shared crawl, dispatch, merge, severity weighting, final report | — |
| **`crawl-render-audit`** | **reach** and **read** — can a machine fetch the page and see its content? | 7 |
| **`freshness-corroboration`** | **trust** — is the content current, is the entity unambiguous, does anything off-site corroborate it? | 4 |
| **`engagement-audit`** | **stay** — a visitor deep-linked mid-journey, do they have orientation and a next step? | 10 |

**21 checks in total.** Full per-check severity criteria are in each skill's
`SKILL.md`; the evidence behind them is in each skill's
`references/field-evidence.md`.


### The engagement half — why visitors who arrive don't stay

Ten of the twenty-two checks cover the brief's second half, and the scenario
they model is specific: **an assistant deep-links a visitor straight to a
product page or an article, skipping the entire funnel a first-time visitor
would normally walk.** They land cold, mid-journey, with no homepage context.
If that page cannot tell them where they are or where to go next, the visit
ends there.

| check | what ends the visit |
|---|---|
| `orientation` | no `<h1>` (nothing names the page), `<title>`s reused across pages (a tab or citation cannot distinguish them), no `BreadcrumbList` |
| `navigation_depth` | the template sits 3+ clicks from the homepage, so there is no short path back into the site |
| `dead_ends` | the page ships fewer than 5 internal links — real header/footer chrome clears that easily, so below it the page has lost its navigation |
| `next_steps` | the template has **zero** anchors whose visible text reads as an action (buy, book, order, contact, subscribe, get started, request demo) |
| `interstitial_gate` | content is covered by a blocking overlay before it can be read |
| `no_site_search` | 50+ known URLs and no search input anywhere — below that scale small sites navigate fine without one, so it is not scored |
| `search_state_persistence` | search exists, but submits by POST or a nameless form, so no query ever reaches the URL: back button, reload and shared links all lose it |
| `chat_widget_persistence` | a chat widget with no session token in its bootstrap, so navigating a page discards the conversation — several turns of context, not one re-typed query |
| `visible_wayfinding` | no *visible* breadcrumb trail on pages at depth ≥ 2 |
| `content_end_orphaning` | a long-form page (400+ words) ends with no related-posts or read-next module inside `<main>`/`<article>` |

Four of these are deliberately **not** duplicates of a neighbouring check, and
the distinction is the point:

- `visible_wayfinding` vs `orientation` — `orientation` reads `BreadcrumbList`
  JSON-LD, which **a human visitor never sees**. A site can have perfect
  breadcrumb markup and render no trail on screen. Both are checked separately.
- `content_end_orphaning` vs `dead_ends` — `dead_ends` counts *total* links, so
  a normal header and footer clears its threshold even when the article body
  itself ends in nothing. The two measure different failures.
- `search_state_persistence` vs `no_site_search` — having search and having
  *shareable, recoverable* search are different problems with different fixes.
- **Consent banners are classified apart from interstitials.** A cookie/GDPR/
  age-verification notice is routed to its own `consent-banner-blocking`
  condition whose suggested action may only recommend reducing friction and
  scroll-lock — never removing the notice. A checker that tells a site to drop
  its legally-required consent banner is worse than no checker.

One cross-skill behaviour worth noting: when `crawl-render-audit` has already
flagged a template as a JS shell and no `--render` pass ran, `visible_wayfinding`
and `content_end_orphaning` downgrade to `info` and **defer** rather than raise
a second finding for the same root cause — raw HTML cannot distinguish "no
breadcrumb" from "breadcrumb not yet rendered."

Two of these ten were **structurally impossible to trigger** until the crawler
bug in §4.5 was fixed: `navigation_depth` and `visible_wayfinding` needed pages
at depth ≥ 3 and ≥ 2, and the walk never descended past depth 1. Both fire now.

### How the entrypoint composes them

The orchestrator does **one** crawl and hands the same `CrawlResult` to all
three detectors — the detector skills never fetch anything themselves, which is
what keeps the whole audit inside one page budget and one wall clock.

1. **Normalise** the seed URL (bare hostnames become `https://`; non-http
   schemes exit 2).
2. **Build a shared `Budget` + `Fetcher`** — robots consulted per origin and
   re-checked at *every* redirect hop.
3. **Fetch sitemaps**, the cheapest source of both inventory and freshness.
4. **One breadth-first crawl** that samples templates evenly under the budget.
5. **Guard clause** — if zero pages parsed, emit one honest `critical` "Audit
   could not run" finding with the correct diagnosis and record every detector
   as skipped. Never fabricate negative findings from an empty crawl.
6. **Dispatch the three detectors in-process** against the shared crawl.
   `engagement-audit` additionally receives the templates `crawl-render-audit`
   already flagged as JS shells, so it defers instead of raising a duplicate
   finding for the same root cause.
7. **Deduplicate** on `(source_skill, title)`.
8. **Apply citation-relevance weighting** — see §4.
9. **Renumber** ids `F-001…` so output is deterministic.
10. **Generate proactive recommendations**, each gated on the *absence* of the
    corresponding defect so they never fire as consolation for a broken check.
11. **Emit** the report.

Same site → byte-identical report, modulo `audited_at`.

---

## 2. How to run

**Setup** (once):
```bash
cd brand-ai-readiness-audit
pip install -r requirements.txt          # requests, beautifulsoup4
```

**Audit a site** — from the marketplace root:
```bash
python skills/audit-orchestrator/scripts/run.py <url> [flags]
```

| flag | default | purpose |
|---|---|---|
| `--max-pages N` | `20` | cap on pages fetched in the shared crawl |
| `--total-seconds S` | `210` | whole-audit wall-clock budget (hard cap 300) |
| `--out PATH` | *(stdout)* | write the report JSON to a file; parent dirs created |
| `--render` | *(off)* | re-fetch every page with headless Playwright so JS-assembled content becomes visible; enables the `js_dependent_content` check. Needs `pip install playwright && python -m playwright install chromium` |

```bash
# print to stdout (bare hostname auto-normalised)
python skills/audit-orchestrator/scripts/run.py hellobonsai.com

# write to a file with a smaller budget
python skills/audit-orchestrator/scripts/run.py https://www.followupboss.com \
    --max-pages 12 --total-seconds 150 --out out/fub.json

# include the JS-render pass
python skills/audit-orchestrator/scripts/run.py https://linear.app --render
```

Exit `0` on success, `2` on an unusable seed URL. A site that is unreachable or
robots-blocked still exits `0` and emits a report containing one honest
`critical` finding explaining which.

**Tests:**
```bash
pip install -r requirements-dev.txt
python -m pytest tests/ -q              # 70 unit + false-positive tests
python tests/verification/run_checks.py # 49 checks, no external network
```

Runtime is 10–25 s on a typical site, well inside the brief's 5-minute cap.

---

## 3. The report

Validates against
[`skills/audit-orchestrator/references/report-schema.json`](skills/audit-orchestrator/references/report-schema.json).
It meets the brief's required floor and adds fields on top.

```json
{
  "site": "https://example.com",
  "audited_at": "2026-09-11T14:32:00Z",
  "summary": { "total_findings": 6, "critical": 1, "high": 2, "medium": 3,
               "low": 0, "info": 0, "total_recommendations": 2 },
  "findings": [{
    "id": "F-001",
    "title": "…",
    "severity": "critical|high|medium|low|info",
    "evidence": "an observation with a measured ratio or a quoted value",
    "suggested_action": { "summary": "…", "priority": "…",
                          "details": "…", "effort": "quick-win|template-change|platform-migration" },
    "category": "discoverability|engagement",
    "source_skill": "…",
    "affected_urls": ["…"]
  }],
  "proactive_recommendations": [{ "id": "R-001", "title": "…", "rationale": "…", "…": "…" }],
  "coverage": { "checks_run": ["…"], "checks_skipped": [{"check":"…","reason":"…"}],
                "pages_fetched": 15, "robots_disallowed_paths": 0, "elapsed_seconds": 20.1 }
}
```

**Every finding carries its own `suggested_action`** — a summary, a priority
and an `effort` estimate — so a report with 12 findings hands back 12
prioritised fixes. The separate `proactive_recommendations` block is *additional*
to those: the brief's "suggestions beyond the detected problems". A low
recommendation count therefore means few untapped extras, **not** a thin report,
and a high one means more headroom rather than worse health.

Three additions worth calling out:

- **`effort`** on every suggested action, orthogonal to priority — a
  `quick-win` critical and a `platform-migration` critical are not the same ask.
- **`coverage`** — what ran, what did not, and why. A check that could not run
  says so instead of silently contributing nothing.
- **`proactive_recommendations`** — improvements where no defect was found
  (`AggregateRating` once `Product` JSON-LD exists, `ContactPoint`, `FAQPage`,
  `/llms.txt`, `hreflang`), each gated so it cannot fire as consolation for a
  failed check.

---

## 4. Field research — every process, and what it produced

The brief asks solvers to *learn from the wild*: find sites assistants cite
well versus ones they ignore, and work out what makes the difference. This is
the complete account of how that was done, including the hypotheses that were
**tested and refuted**. Raw data is in `research/`; the synthesis is
[`research/findings.md`](research/findings.md), which is the single best entry
point.

### 4.1 The nine processes

| # | process | method | artefact |
|---|---|---|---|
| 1 | **Tier A — citation vs ranking** | 10 commercial queries put to ChatGPT Search, Perplexity, Claude, Gemini, Copilot; every cited URL recorded against that query's Google top 10 | `tier_a_log.csv` (30 rows) |
| 2 | **Tier B — fact retrieval** | ask each assistant one specific verifiable fact (price, trial length, warranty, kcal); compare against ground truth fetched from the page | `tier_b_log.csv` (21 rows) |
| 3 | **Tier C — entity collision** | unconstrained "what is X?" for a coined name, a dictionary word, and a one-letter neighbour of another company | `tier_c_log.csv` (9 rows) |
| 4 | **Tier D — assistant self-report** | ask assistants *why* they did not cite a specific page, then independently test every mechanical claim they make | `tier_d_log.csv` (8 claims) |
| 5 | **Calibration corpus** | capture HTML through the *same* `Fetcher` the audit uses, labelled `cited` / `ignored` / `fixture` | `capture_research_corpus.py` → `measurements.csv`, `tests/fixtures/` |
| 6 | **Access-layer prevalence screen** | robots AI-crawler directives + UA-conditional serving across **all 266** Tier A domains | `screen_access_layer.py` → `access_screen.csv` |
| 7 | **Matched cohorts** | two controlled cited-vs-ignored runs holding site *type* constant | `research/runners/*.sh` |
| 8 | **False-positive sweep** | mine the firing rate of every check across 47 generated reports | Findings 12, 14 |
| 9 | **Blind prediction tests** | two cited/ignored pairs audited without knowing the label, prediction registered first | Finding 13 |

`tier_a_log.csv` is generated by `build_tier_a_log.py`, which **derives** the
`ignored` column rather than storing it by hand, so the overlap statistics
cannot drift away from the raw capture.

### 4.2 Key findings that shaped the checks

**Ranking and citation are nearly disjoint.** Across 336 Google-ranked URLs the
assistants cited 27 — **8.0%** (ecommerce 4.5%, appliances 8.9%, SaaS 13.3%).
A brand can hold page-one rankings and be absent from assistant answers. This
is why the project exists and why it is not an SEO audit.

**A cited fact has to exist as literal rendered text.** Every one of Gemini's
citations for one query was a `#:~:text=` scroll-to-text fragment anchored to an
exact visible string, including a price. A fact that lives only in `Offer.price`
JSON-LD or inside an image cannot be anchored that way. → drives
`fact_explicitness`'s phantom-fact rule.

**`text_to_code_ratio` alone is not diagnostic for render-gap.** The
SSR-with-heavy-JS band (Shopify, Next.js, Nuxt, Angular) overlaps the true-shell
band, so `render_gap` requires `word_count` to fire alongside the ratio. On the
current corpus this produces zero critical findings on 11/11 ignored pages and
10/11 cited pages.

**Entity collision comes from name proximity, not common words.** "What is
Bonsai?" resolved cleanly to the SaaS for 3/3 assistants despite colliding with
a dictionary word. Asked about **Wiz**, ChatGPT Search assumed a typo and
answered entirely about **Wix** — wholesale identity substitution. → supports
`entity_identity`'s `Organization` + `sameAs` rules.

**Some sites are uncited because robots.txt says so.** Screening all 266
domains: **3 of 65** ignored domains block every citation-critical crawler
(amazon.in, nytimes.com, reddit.com) against **0 of 150** cited domains. A clean
separation → scored `critical`. But blocking *some* AI crawler occurs on
**20.7% of cited** domains versus 18.5% of ignored — it demonstrably does not
prevent citation → scored `low`. → `ai_crawler_block`, three tiers.

**robots.txt policy is not what the server actually serves.** Six domains
return 200 to a browser and 401/403/429 to an honest non-browser client, one of
them with a robots.txt that blocks nothing. → `bot_hostile_edge`.

### 4.3 What was refuted — recorded, not buried

These mattered as much as the positives, because each one prevented a check
that would have generated false positives on unseen sites.

- **Content density.** Cited pages showed 4.2× the text-to-code ratio at
  identical word counts — but the cited class was enterprise-weighted and the
  ignored class was small D2C. A matched cohort shrank the gap from 2.40× to
  **1.34×** (p = 0.147, not significant). The 4.2× figure is partly measuring
  engineering budget. **No threshold was tuned to it.**
- **First-party self-promotion.** ChatGPT explained that it down-weights a brand
  blog crowning its own product. The cited control does it harder —
  greensoul.online names its own chair "Best Overall 🏆" and was cited twice.
  Refuted in both its crude and refined forms.
- **Content-end orphaning as a citation signal.** Cohort #1 gave 7/7 ignored vs
  2/5 cited (p = 0.046) and the check was raised to `high`. Cohort #2, larger
  and in a different stratum, gave 8/10 vs 5/9 (p = 0.259). **The raise was
  reverted.**

### 4.4 The finding that bounds everything

**"Cited" is mostly not a property of the website.** Across 30 assistant pairs
asked the *identical* query:

- mean domain-level citation overlap: **0.073**
- assistant pairs sharing **zero** domains: **15 of 30**
- citations made by exactly one assistant: **187 of 210 (89%)**
- domains agreed on by 3+ assistants: **3**

Whether a given site is cited is largely a property of the individual retrieval
run. Three consequences, all load-bearing for how this marketplace is built:

1. No check separates cited from ignored sites, because the label is ~93% noise
   at the pairwise level. Three independent attempts confirmed this.
2. "Ignored by all assistants" usually means *not sampled*, not *defective* —
   which is why most ignored sites carry no `critical` finding.
3. **Tuning severities to correlate with citation would be fitting to noise.**
   No severity in this report is calibrated against the cited/ignored label.

### 4.5 Auditing the auditor — six defects found in our own reports

The largest single source of accuracy gains was not new field research. It was
asking three questions *across* the 47 reports the tool had already produced —
questions no single report can answer.

**"Which checks fire on everything?"** A finding present on ~100% of sites
carries no information.

| check | fired on | cause |
|---|---|---|
| Template orphaned | **106%** | The breadth-first walk is capped at half the page budget, so most templates were sampled by sitemap fill and carried `depth == -1` *by construction*. The evidence line asserted "no internal link on the site points to them", which was untrue for most pages it named. Now consults the link graph. |
| No related/next content | **96%** | "Links after the last `<p>`" is a fragile proxy: `blog.hubspot.com` places its `Related Articles` module *before* a trailing date paragraph, yielding zero onward links on a 10,500-word article. Now detects the module directly. |

**"Which checks never fire?"** `navigation_depth` and `visible_wayfinding` had
produced **zero** findings across 47 reports. Both are correct code — fed
synthetic pages at the right depth, both fire. The crawl never produced such
pages: the measured depth distribution was **always `{-1, 0, 1}`**, because a
homepage links to 100+ pages and the queue filled with depth-1 URLs before any
depth-2 URL was dequeued. Bounding frontier fan-out to 2 links per page fixed
it; both checks are now live.

**"Why did a 1,050-page site produce a 6-page audit?"** `khoj.city` 301s to
`www.khoj.city`, and its sitemap declares 1,050 `www` URLs. The crawler scoped
itself from the *requested* seed and matched hosts exactly, so the entire
sitemap and link graph read as off-site — and `coverage` reported **no
limitation**, so the report looked complete. Apex↔www redirects are extremely
common, making this a generalisation bug that would have hit a large fraction of
unseen sites. Fixed: 6 → 20 pages, 2 → 11 findings.

Two smaller ones from the same sweep: a `low`-severity `/cart` finding was
vetoing every site-wide recommendation (11 findings, **zero** recommendations),
and the duplicate-title check was comparing a page against **itself** because
`pages` is keyed by normalised URL while `page.url` is post-redirect.

**The pattern:** every one of these was the harness measuring *itself* — the
crawl budget read as orphaning, the crawl budget read as shallow navigation, an
exact host match splitting a site in two, a de-emphasised finding vetoing
advice. None was visible in any individual report. All six are pinned by
regression tests.

### 4.6 One gap closed late: the brief's own example finding

The three structured-data conditions were all site-wide — they pass as soon as
*one* page anywhere carries markup. So a site whose homepage declares an
`Organization` while every product page ships nothing read as healthy. That is
precisely the brief's worked example ("No JSON-LD structured data on product
pages; 0/12 contain schema.org markup") and it was **not detected at all**.

Found on royalcanin.com: five product templates, no `Product` markup anywhere,
and not one finding from the site-wide checks. Now a `high`, template-scoped
condition — verified to stay silent on supertails.com, whose product pages carry
`Product`, `Offer` and `AggregateRating`.

---

Coverage of every Round-2 Appendix concept (A-F) is mapped check-by-check in
[`docs/round2-appendix-coverage.md`](docs/round2-appendix-coverage.md).

## 5. Severity: two axes, not one

Severity is a function of **blast radius** (site-wide > template > page) and
**position in the funnel** (reach precedes read precedes extract) — see
[`skills/audit-orchestrator/references/severity-rubric.md`](skills/audit-orchestrator/references/severity-rubric.md).

The matched cohort exposed a flaw in using blast radius alone: a render gap on
`/cart` scored `high`, outranking an article-template dead end at `medium`. No
assistant will ever cite a shopping cart. So `common/citation_relevance.py`
adds a second axis: a finding whose affected URLs are **all** post-decision
(cart, checkout, account, login, wishlist, internal search, order tracking) is
de-emphasised by exactly one tier, with the reason written into its evidence.

Deliberately conservative — nothing is suppressed, `low` bottoms out rather than
vanishing, site-wide and unattributed findings are never touched (absence of
URLs is not evidence of irrelevance), one citable URL keeps full severity, and
matching is segment-anchored so `/products/searchlight-candle` is not mistaken
for a search page.

---

## 6. Scope: what this audit does *not* claim

Citation is a five-stage funnel. This marketplace observes the stages a crawler
can observe:

| stage | question | covered |
|---|---|---|
| 1. **Crawlable** | can an automated client fetch it? | **yes** — robots, AI-crawler directives, WAF/edge refusal, render gap |
| 2. **Indexed** | is it in *this assistant's* index yet? | **no** — not observable from the site; publication recency is reported as `info` |
| 3. **Retrieved** | does it match the assistant's *rewritten* query? | **no** — assistants do not disclose rewrites |
| 4. **Selected** | chosen over the other candidates? | **partial** — structured data, entity identity, fact explicitness, optional off-page corroboration |
| 5. **Cited** | attributed in the answer? | n/a — a property of the assistant |

**No finding in this report predicts citation, and a clean report is not a
promise of one.** The worked counter-example is documented in
`research/findings.md`: a page ranked 2nd in Google, cited by no assistant, with
a clean stage-1 audit. Every on-page hypothesis was tested and refuted; what
remained was that the article was two days old when the queries ran.

Every unverified claim in the marketplace is listed in
[`docs/needs-verification.md`](docs/needs-verification.md) rather than asserted.

---

## 7. Guardrails

- **Recommend-only.** Never POSTs, never authenticates, never modifies. Every
  HTTP call goes through `common.fetch.Fetcher`, which is `GET`-only.
- **Robots-aware.** Enforced at every redirect hop, not just at the seed. A
  robots.txt that returns 5xx is treated as *disallow*, not *allow*.
- **Budgeted.** Shared page cap, wall-clock deadline, per-origin politeness
  delay charged to the budget, and a response size cap.
- **Deterministic.** Same site → byte-identical report modulo `audited_at`. No
  SERP dependency, no API key, no external service needed to resolve the
  manifest.
- **Degrades honestly.** A transport failure on one host skips that URL rather
  than aborting the audit; a check that cannot run is recorded in
  `coverage.checks_skipped` with its reason.

## 8. License

MIT. See each skill's `SKILL.md` frontmatter.
