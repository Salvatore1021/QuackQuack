# Field evidence — audit-orchestrator

Moved out of SKILL.md to keep it lean, per the progressive-disclosure
guidance in the brief. Every claim here is reproducible from the CSVs in
`research/`; the full synthesis is `research/findings.md`.

---

## What this audit does and does not model

Being cited by an assistant is a five-stage funnel. This marketplace observes
the stages a crawler can observe, which is not all of them. Stating the
boundary is part of the report's honesty contract: **no finding here predicts
citation, and a clean report is not a promise of one.**

| stage | question | covered |
|---|---|---|
| 1. **Crawlable** | can an automated client fetch the page at all? | **yes** — `crawlability` (robots block, AI-crawler directives, WAF/edge refusal), `render_gap`, `js_dependent_content` |
| 2. **Indexed** | is the page in *this assistant's* retrieval index yet? | **no** — not observable from the site. `modification_signals` reports publication recency as `info` because a very new page is routinely absent from assistant indexes while already ranking in search |
| 3. **Retrieved** | does it surface for the query the assistant actually issues, after its own rewriting and fan-out? | **no** — assistants rewrite queries and do not disclose the rewrites |
| 4. **Selected** | among retrieved candidates, is this one chosen? | **partial** — `external_corroboration` (dependency-injected, no adapter ships), `structured_data`, `entity_identity`, `fact_explicitness` |
| 5. **Cited** | is it attributed in the answer text? | n/a — a property of the assistant, not the site |

Field research (`research/findings.md`) makes the gap concrete. Across 336
Google-ranked URLs, assistants cited 27 — 8.0%. The worked counter-example is
kreo-tech.com: Google rank 2 for its target query, cited by no assistant, and a
clean stage-1 audit. Every on-page hypothesis was tested and refuted — no
robots block, no render gap, content density and first-party self-promotion
both ruled out by a cited control on the same platform doing the same things
harder. What remained was stage 2: the page was two days old when the queries
ran, against cited pages of 12 to 176 days.

**A stronger statement, added after Finding 11.** Across 30 assistant pairs
asked the identical query, mean domain-level citation overlap is **0.073**, and
**half the pairs share no domains at all**; 89% of citations in the corpus came
from exactly one assistant. Whether a given site gets cited is therefore mostly
a property of the individual retrieval run, not of the site. This is not a
limitation that more checks would fix — it bounds what any on-page audit can
claim, and it is why no severity in this report is tuned to correlate with
citation. Doing so would be fitting to a label that disagrees with itself half
the time.

Read the findings accordingly. They are real, checkable defects worth fixing,
and fixing them removes reasons an assistant *cannot* use the page. They do not
add up to a prediction that it will.

## Calibration reference class

Every threshold in this marketplace is calibrated against
`research/measurements.csv`, which is captured once by
`research/capture_research_corpus.py` and never read at runtime. What that corpus is
made of determines what "healthy" means, so it is stated explicitly here.

The corpus labels every captured page with a `citation_status`:

- **`cited`** (n=11) — pages an assistant verifiably cited in
  `research/tier_a_log.csv`, or used as the correct-answer source in
  `research/tier_b_log.csv`. These are the positive control. A page in this
  class that the audit calls broken is a false positive by construction: an
  assistant demonstrably read it.
- **`ignored`** (n=11) — pages that ranked in Google's top 10 for the same
  query and that no assistant cited.
- **`fixture`** (n=7) — retained small-site fixtures that are the only
  evidence behind the shell, thin-content, invalid-JSON-LD and
  no-structured-data thresholds.

An earlier revision of the corpus used D2C storefronts as its "healthy" class.
The Tier A study showed that was the wrong reference class — across 336
Google-ranked URLs the assistants cited 27 (8.0%), and storefront pages were
the least-cited class of all — so the corpus was rebuilt around demonstrated
citation rather than assumed health.

**What this report does not claim.** Across the corpus the audit produces
comparable, low-severity output on both classes (no critical findings on
either side; 4-7 findings per site). The checks measure technical reach, read
and engagement hygiene, all of which are genuinely worth fixing — but they are
**not a model of whether an assistant will cite a site**, and no severity in
this report should be read as a citation prediction. The one signal that did
separate the two classes in the corpus (text-to-code density, 4.2x median
difference at identical word counts) is documented in
`../crawl-render-audit/SKILL.md` and deliberately has no threshold tuned to it
yet, because n=22 with a template confound is not enough to set one.

