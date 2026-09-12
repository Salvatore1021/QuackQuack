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

**3. It found mechanical causes of non-citation that nothing else detects.**
Screening all 266 domains in the corpus: **3 of 65** ignored domains block every
citation-critical crawler by name in robots.txt — amazon.in, nytimes.com,
reddit.com — against **0 of 150** cited ones. Zero false positives across the
entire cited population. Six domains serve browsers `200` and an honest crawler
`403`. And the profiles a site nominates as proof of its own identity (`Organization.sameAs`) are **fetched and verified** — a dead LinkedIn URL breaks the cross-reference an assistant would use, and fails silently because nothing on the site looks wrong. One site cited by two assistants serves every non-JS client a Cloudflare
challenge instead of its content. A major pet-food brand runs five product
templates with no `Product` markup at all. These are real, fixable, and
invisible to a site owner reading their own pages in a browser.

**4. It knows the limit of its own evidence — and says so in the report.**
Measured: across 30 assistant pairs asked the *identical* query, mean citation
overlap is **0.073**, and **89%** of citations came from exactly one assistant.
Citation is therefore substantially a property of the retrieval run, not the
site. That does **not** make the findings above less real — a robots block is a
robots block. It means this tool reports *verified barriers*, and declines to
sell a citation-probability score it cannot support. No severity here is tuned
to correlate with the cited/ignored label, because that label disagrees with
itself half the time.

**5. Most of the engineering effort went into false positives, not features.**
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
└── tests/                         99 tests + a 49-check verification suite
```

### The four skills and why the work is split this way

The decomposition follows the **funnel a page must survive to be cited**, not
arbitrary code boundaries. Each skill owns one stage, so a finding's source
skill tells you immediately which stage failed.

| skill | owns | checks |
|---|---|---|
| **`audit-orchestrator`** ★ | one shared crawl, dispatch, merge, severity weighting, final report | — |
| **`crawl-render-audit`** | **reach** and **read** — can a machine fetch the page and see its content? | 7 |
| **`freshness-corroboration`** | **trust** — is the content current, is the entity unambiguous, does anything off-site corroborate it? | 5 |
| **`engagement-audit`** | **stay** — a visitor deep-linked mid-journey, do they have orientation and a next step? | 10 |

**23 checks in total.** Full per-check severity criteria are in each skill's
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

**`--render` (optional, JS-heavy sites).** By default the audit reasons about
what a *non-executing* crawler sees — the right default, because that is what
most assistant crawlers are. `--render` adds a Playwright pass.

**It is strictly additive.** The detectors run over the raw HTML first and those
findings are always kept; rendering may only contribute what raw could not find.
That ordering is deliberate: an earlier version replaced the DOM before the
checks ran, which *deleted* two `high` render gaps and five other real findings
on rtings.com — making the report rosier on exactly the site with the worst
non-JS discoverability.

Measured on rtings.com (Google rank 1, cited by Claude): **165 → 3,828 visible
words (23.2×)**, turning a `medium` "template looks thin" into a `high`
*"7/8 pages arrive as near-empty shells to a non-executing crawler"*. Report goes
16 → 18 findings, none lost. Costs ~55s vs ~17s.

Most sites are **not** shells — linear.app, notion.com, supertails and kakolis
all measured 1.0–1.1×. The flag earns its place on the minority that are.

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
python -m pytest tests/ -q              # 99 unit + false-positive tests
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

## 4. Field research

The brief asks solvers to *learn from the wild*. All raw data is in
`research/`; the full write-up is
**[`research/findings.md`](research/findings.md) — 14 findings, read that first.**
This is the summary.

### The nine processes

| # | process | artefact |
|---|---|---|
| 1 | **Tier A** — which URLs 5 assistants cite for 10 commercial queries, vs Google's top 10 | `tier_a_log.csv` (30 rows) |
| 2 | **Tier B** — can an assistant retrieve one specific verifiable fact? | `tier_b_log.csv` (21) |
| 3 | **Tier C** — does it resolve a name-colliding brand correctly? | `tier_c_log.csv` (9) |
| 4 | **Tier D** — ask assistants *why* they didn't cite a page, then test every claim | `tier_d_log.csv` (8) |
| 5 | **Calibration corpus** — HTML captured through the audit's own `Fetcher`, labelled cited/ignored | `measurements.csv`, `tests/fixtures/` |
| 6 | **Access screen** — robots AI directives + UA-conditional serving across **all 266** domains | `access_screen.csv` |
| 7 | **Matched cohorts** — two controlled cited-vs-ignored runs, site type held constant | `research/runners/` |
| 8 | **False-positive sweep** — firing rate of every check across 47 generated reports | Findings 12, 14 |
| 9 | **Blind prediction tests** — two cited/ignored pairs, prediction registered before the reveal | Finding 13 |

`tier_a_log.csv` is generated by `build_tier_a_log.py`, which *derives* the
`ignored` column, so the overlap statistics cannot drift from the raw capture.

### What it established

- **Ranking and citation are nearly disjoint.** 336 Google-ranked URLs → 27 assistant citations (**8.0%**). This is not an SEO audit.
- **A cited fact must be literal rendered text.** Every Gemini citation for one query was a `#:~:text=` fragment anchored to an exact visible string, including a price. → `fact_explicitness`.
- **`text_to_code_ratio` alone is not diagnostic.** The SSR-with-heavy-JS band overlaps the true-shell band, so `render_gap` requires `word_count` to fire too.
- **Entity collision comes from name proximity, not common words.** "What is Bonsai?" resolved cleanly 3/3; "Tell me about Wiz" made ChatGPT answer entirely about **Wix**. → `entity_identity`.
- **Some sites are uncited because robots.txt says so.** 3/65 ignored domains block every citation-critical crawler, vs **0/150** cited. Blocking only *secondary* crawlers occurs on 20.7% of **cited** domains — so that tier is scored `low`, not `high`.
- **robots.txt policy ≠ what the server serves.** Six domains answer a browser `200` and an honest crawler `401/403/429`.

### What it refuted — recorded, not buried

Each refutation prevented a check that would have false-positived on unseen sites.

- **Content density.** 4.2× gap shrank to **1.34× (p = 0.147)** once company size was controlled. No threshold tuned to it.
- **First-party self-promotion.** The cited control does it harder — greensoul.online crowns its own chair "Best Overall 🏆" and was cited twice.
- **Content-end orphaning as a citation signal.** Cohort #1 gave p = 0.046; cohort #2 gave **p = 0.259**. The severity raise was **reverted**.
- **"Authority drives citation."** Turned out to be an artefact: 100% of the `ignored` set came from Google's top 10 *by construction*.

### The bound on all of it

Across 30 assistant pairs asked the **identical** query: mean citation overlap
**0.073**, half the pairs share **zero** domains, **89%** of citations came from
one assistant. Citation is substantially a property of the retrieval run.

That doesn't weaken the findings above — a robots block is a robots block. It
means this tool reports **verified barriers** and declines to sell a
citation-probability score it cannot support.

### Auditing the auditor

Six defects were found not by new field research but by asking questions *across*
the 47 reports the tool had already produced. All are detailed in
`findings.md` §12–14 and pinned by regression tests.

| question | what it found |
|---|---|
| *What fires on everything?* | orphan check at **106%** (measuring the crawl budget, not the site); content-end at **96%** (a fragile positional proxy) |
| *What never fires?* | `navigation_depth` and `visible_wayfinding` — **0 findings in 47 reports**, because the walk never descended past depth 1 |
| *Why did a 1,050-page site produce a 6-page audit?* | apex→www redirect split the origin; the entire sitemap read as off-site, and coverage reported **no limitation** |

Plus: a `low` `/cart` finding vetoing every site-wide recommendation, a
duplicate-title check comparing a page against **itself**, and — the brief's own
worked example — **no check for a product template missing `Product` markup**,
found on royalcanin.com (five product templates, zero markup).

Every one was the harness measuring *itself*. None was visible in any single
report.

---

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
