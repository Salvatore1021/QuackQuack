# Severity Rubric

How observed evidence maps to a severity tier, and how a tier maps to action priority. Applied by `audit-orchestrator/scripts/aggregate.py` so that every lane's findings are scored on one scale rather than three.

The rubric exists to make severity **reproducible**. Two runs over the same evidence must land on the same tier, and a reader must be able to check the assignment against the evidence line without trusting the auditor's judgment.

---

## The two questions that set a tier

Severity is a function of two things, in this order:

1. **Blast radius** — does this break the whole site, a template (a page *type*), or a single page?
2. **Position in the discovery funnel** — a page must be *reached*, then *read*, then have a fact *extracted* from it. A failure earlier in that chain makes every later step irrelevant, so it outranks them.

A site-wide crawl block is worse than a site-wide markup gap because reaching precedes reading. A missing `Product` schema across every product page is worse than one broken link, because a template failure multiplies.

---

## Tiers

### `critical`
The brand is effectively **invisible or unusable** to an AI assistant, site-wide. Nothing downstream can compensate.

- Site-wide crawl block (`robots.txt` disallowing `/`, or a site-wide `noindex`).
- Primary content renders only after JavaScript, with an essentially empty raw HTML shell, across the whole site.
- The site is unreachable or errors for a standard crawler while serving humans normally.

*Evidence bar:* must be demonstrated site-wide, not inferred from one page. One blocked path is not a critical finding.

### `high`
A **whole page type** fails a funnel step, or a currently-wrong fact is what assistants will repeat.

- No structured data on any page of a commercially important template (product, article, location).
- A superseded claim (old price, old branding) is better corroborated across the web than the current one.
- Key facts exist only inside images or scripts across a template — never in extractable text.
- Structured data present but invalid, so it is discarded rather than used.

*Evidence bar:* a ratio across sampled pages of that type (`0/12 product pages…`), or, for corroboration, named independent sources carrying the stale value.

### `medium`
A real defect that **degrades** discovery or engagement without preventing it. The fact is reachable but harder to trust, find, or act on.

- Structured data present but incomplete — missing the fields that carry the answer (price, availability, address).
- No modification signals: no on-page date, no `Last-Modified`, no sitemap `lastmod`, so currency cannot be established.
- Important content sits deeper than three clicks from the entry point.
- Entity-identity ambiguity with no disambiguating markup (`sameAs`, distinguishing descriptors).
- No orientation affordances for a visitor arriving mid-journey: no site search, no breadcrumbs, no related content.

### `low`
A narrow or single-instance defect. Real, checkable, worth fixing — but bounded.

- A handful of broken internal links.
- One page missing a canonical tag where siblings have one.
- Sitemap listing URLs that 404 or redirect.
- Inconsistent brand naming in body copy where markup is otherwise correct.

### `info`
Observed and worth recording, but not itself a defect — usually a **limit on what could be verified**, or a fact a reader needs to interpret the rest of the report.

- A section of the site is `robots.txt`-disallowed and was therefore not audited (respecting the rule is correct behavior; the reader still needs to know the gap exists).
- Scan budget capped the crawl before the full sitemap was covered.
- A check was skipped for lack of a required tool.

`info` findings must also appear in the `coverage` block. The tier is for *stating a gap in the audit*, never for downgrading a defect that was inconvenient to prove.

---

## Tier → action priority

| Severity | `suggested_action.priority` |
|---|---|
| `critical` | `critical` |
| `high` | `high` |
| `medium` | `medium` |
| `low` | `low` |
| `info` | `low` |

The mapping is 1:1 except at `info`, because the priority enum has no `info` tier — an action worth writing down is worth doing. Deviating from this mapping requires a stated reason in the finding's `suggested_action.details`; the only routine case is a `medium` defect with an unusually cheap fix, which may be raised to `high` priority when the effort is trivial and the payoff is template-wide.

**This is enforced, not advisory.** `common/schema.py` rejects any finding whose priority differs from the default above unless `suggested_action.details` is non-empty. An unexplained deviation is how a rubric quietly stops being the thing that decides priority.

---

## Defect or proactive recommendation?

This decides which array an item lands in, and it is a **binary test**:

> Is there an observation on this site that is wrong, missing, or broken?

- **Yes** → `findings[]`, with an `evidence` string stating what was observed.
- **No** → `proactive_recommendations[]`, with a `rationale` stating why the change would help.

Worked examples:

| Item | Array | Why |
|---|---|---|
| Product pages have no JSON-LD | `findings[]` | Something required is absent |
| JSON-LD is present and valid; adding `aggregateRating` would strengthen it | `proactive_recommendations[]` | Nothing is broken |
| No site search on a 400-page catalogue | `findings[]` | An orientation affordance a site this size needs is missing |
| Site search exists; adding an AI-referral landing pattern would help | `proactive_recommendations[]` | An improvement, not a gap |
| Only the official site carries the 2024 rebrand | `findings[]` | Corroboration deficit is observable |
| Corroboration is healthy; a press-release cadence would keep it that way | `proactive_recommendations[]` | Forward-looking |

**The failure mode this prevents:** writing a proactive suggestion as an `info` finding. That inflates `total_findings` with non-problems, which reads as padding. If nothing is broken, it is not a finding.

---

## Evidence quality bar

A finding is only as good as its `evidence` string. Required of every one:

- **States an observation, not a conclusion.** `"0/12 product pages contain schema.org markup"` — not `"structured data is inadequate"`.
- **Is countable or quotable.** A ratio, a header value, a URL, a quoted snippet.
- **Is independently checkable.** A reader with the URL should be able to confirm it.
- **Names its sample.** `"Crawled 12 product pages"` establishes what the ratio is out of.

Evidence that merely restates the title is a false positive waiting to happen, and gets the finding dropped in aggregation rather than downgraded.

---

## Confidence in the underlying mechanism

Severity (above) scores how bad an observed defect is. **Confidence** is a
separate axis: how sure we are that fixing it actually produces the claimed
benefit. The two are easy to conflate because both show up as "how much does
this matter," but they answer different questions — a `critical` finding can
rest on a rock-solid mechanism (a robots.txt block) or a `medium` finding can
rest on a claim nobody has confirmed (a chat widget's session survives
navigation, inferred from a static HTML scan). Every check across the three
detector skills is labeled with one of four confidence tiers in its own
`references/confidence-notes.md`, and every proactive recommendation is
labeled in `skills/audit-orchestrator/references/recommendation-confidence.md`:

- **strong evidence** — the claimed consequence follows from a protocol,
  parsing, or interaction mechanism that holds regardless of which consumer
  (crawler, browser, human, assistant) is involved. Example: a robots.txt
  disallow rule means a compliant crawler never issues the request at all —
  the blocked page is structurally unreachable, not just less likely to be
  seen. Invalid JSON-LD is the same shape of claim: a spec-compliant JSON
  parser cannot partially consume malformed JSON, so a broken block is
  discarded outright, not degraded.
- **moderate evidence** — a widely observed, often vendor-documented
  correlation with no absolute guarantee. Canonical tags and sitemap
  `lastmod` are explicitly described by Google itself as *hints*, not
  directives; well-established web-usability findings (click depth,
  duplicate titles, missing H1) correlate with worse outcomes without
  causally guaranteeing one for any individual visitor.
- **weak/contested evidence** — a popular recommendation, often repeated
  SEO/content-marketing advice extended to AI assistants by analogy, with no
  confirmed causal effect for that extension. `llms.txt` is the canonical
  example: a community-proposed convention with no publicly confirmed
  adoption by any major AI-assistant vendor.
- **UNVERIFIED — needs field check** — a claim about a specific, currently
  opaque consuming system's internal behavior (how a given assistant weighs
  conflicting signals, whether a given assistant's crawler consumes
  sitemaps, whether a static HTML scan actually predicts a widget's runtime
  session behavior) that cannot be honestly sorted into the three tiers
  above without guessing. Every `UNVERIFIED` item across the marketplace is
  also listed in `/audit-plan/needs-verification.md` for a human to check
  directly against a live target.

**This label does not change severity, and it does not remove or soften any
check.** A `high` finding backed by weak evidence still fires as `high` — the
label is there so a reader prioritizing a long list of fixes can choose to
work through `strong`-evidence items first, on the reasonable assumption that
those are guaranteed to help, before spending effort on items whose benefit
is plausible but unconfirmed.
