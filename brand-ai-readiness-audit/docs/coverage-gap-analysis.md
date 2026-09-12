# Coverage gap analysis: off-site discoverability vs. on-site engagement

Source reviewed: every `SKILL.md` and `references/` file under
`brand-ai-readiness-audit/skills/` (audit-orchestrator, crawl-render-audit,
freshness-corroboration, engagement-audit), cross-checked against the check
implementations in each skill's `scripts/checks/`.

This document only analyzes and proposes. Nothing in the marketplace has been
changed.

---

## 1. Table of every distinct check currently implemented

"Distinct check" = one check function (one file under `scripts/checks/`), not
one severity tier — most checks emit findings at more than one severity
depending on what they observe.

| # | Skill folder | Check (file) | What it detects | Category |
|---|---|---|---|---|
| 1 | crawl-render-audit | `crawlability.py` | robots.txt disallow, `noindex`, missing/drifted canonical | off-site discoverability |
| 2 | crawl-render-audit | `render_gap.py` | raw-HTML text-to-code ratio / word count too low (JS shell, non-render mode) | off-site discoverability |
| 3 | crawl-render-audit | `structured_data.py` | JSON-LD/microdata/OpenGraph absent, invalid, or missing an entity type | off-site discoverability |
| 4 | crawl-render-audit | `fact_explicitness.py` | facts declared in JSON-LD but absent from visible text; image-heavy pages with facts in pixels | off-site discoverability |
| 5 | crawl-render-audit | `orphaned_pages.py` | pages reachable only via sitemap, never via the link graph | off-site discoverability |
| 6 | crawl-render-audit | `sitemap_health.py` | sitemap missing, `<lastmod>` coverage low, parse errors, dead sitemap entries | off-site discoverability |
| 7 | crawl-render-audit | `js_dependent_content.py` | rendered word count ≫ raw word count (Playwright `--render` mode only) | off-site discoverability |
| 8 | freshness-corroboration | `modification_signals.py` | no freshness signal anywhere, or newest signal >365 days old | off-site discoverability |
| 9 | freshness-corroboration | `entity_identity.py` | no entity JSON-LD; entity JSON-LD present but no `sameAs` links | off-site discoverability |
| 10 | freshness-corroboration | `fact_freshness_delta.py` | `Last-Modified` / `dateModified` / `<lastmod>` disagree by >180 days | off-site discoverability |
| 11 | freshness-corroboration | `external_corroboration.py` | brand name has zero independent-domain search results, or none match declared `sameAs` domains — **opt-in only**, requires a caller-supplied `search_fn`; skipped by default in every standalone and orchestrator run | off-site discoverability |
| 12 | engagement-audit | `orientation.py` | missing `<h1>`, duplicate `<title>` across pages, no `BreadcrumbList` JSON-LD anywhere | on-site engagement |
| 13 | engagement-audit | `navigation_depth.py` | a template only reachable at click-depth ≥3 from the homepage | on-site engagement |
| 14 | engagement-audit | `dead_ends.py` | a template-majority of pages with fewer than 5 internal links | on-site engagement |
| 15 | engagement-audit | `next_steps.py` | a template where no page's anchor text matches any CTA phrase | on-site engagement |

Not counted as an implemented check: `superseded_claims_corroboration`,
listed in `freshness-corroboration/SKILL.md` as explicitly **out of scope**
(a documented human protocol against live assistants, not code in this repo).

## 2. Count per category

| Category | Checks | Skills contributing |
|---|---|---|
| Off-site discoverability | **11** (10 that run by default + 1 opt-in) | crawl-render-audit (7), freshness-corroboration (4) |
| On-site engagement | **4** | engagement-audit (4) |

Ratio: **11 : 4 ≈ 2.75 : 1** (or 10 : 4 = 2.5 : 1 counting only checks that run
by default). Either way this clears the ~2:1 threshold — three of the
marketplace's four skills, and 7 of its 8 non-orchestrator SKILL.md
"procedure" sections, are dedicated to getting an assistant *to* the page and
getting facts *out of* it. Only one skill asks what happens to a visitor
*after* the click lands, and it asks only four questions.

This matches a gap the marketplace's own documentation already flags but
never fills in code: `references/severity-rubric.md` cites **"No site search
on a 400-page catalogue"** as a worked example of an engagement `findings[]`
entry (line "No site search on a 400-page catalogue | `findings[]` | An
orientation affordance a site this size needs is missing") — but no check
in `engagement-audit/scripts/checks/` tests for site search at all. The
rubric describes a check the implementation doesn't have.

## 3. Gap: proposed new engagement checks

All five below produce evidence in the same style already used across the
marketplace — a countable ratio, a named sample, a quoted value — per the
evidence-quality bar in `references/severity-rubric.md`. None require a new
network capability; two benefit from (but do not require) the same
`--render` Playwright pass `js_dependent_content.py` already uses.

### A. `interstitial_gate` / `consent_banner_blocking` — content gated before any text renders

**Revised after review.** The first draft scored every full-viewport,
scroll-locked overlay as a single "medium" `interstitial_gate` finding
regardless of *what* the overlay was for. That conflates two situations that
call for opposite advice: a GDPR/CCPA cookie-consent banner or an
age-verification gate is often legally required, typically ships with a
reachable one-click accept in the raw HTML, and should never be told to
"remove or defer" itself — that suggested_action would be actively bad
advice a site operator should not follow. An email-capture modal or an
app-download nag serves no such purpose and really should be removed or
deferred. One check with one severity cannot say both things, so the check
is split into two classifications sharing one detector.

**Gap it closes:** none of the four original engagement checks look at what
sits *between* page-load and the first paragraph of real content. A visitor
who lands from an assistant citation and is immediately met with a blocking
overlay never reaches the text the assistant promised — an engagement
failure even though `render_gap`/`structured_data` in crawl-render-audit
would see the page as fine (the content is present in the DOM, just
visually blocked).

**Detection approach:** in the DOM (raw HTML by default; the rendered DOM
when a `--render` pass was performed — see the cross-skill note under D/E
below, which applies here too since an overlay injected only by JS is
invisible to a raw-HTML pass), flag elements matching interstitial
heuristics: `position: fixed` (or `position: absolute` sized to the
viewport) combined with a high `z-index`, appearing before or alongside the
main content block. Every match is then routed into exactly one of two
classifications by inspecting its class/id/text for vocabulary, checked in
this order (consent vocabulary wins on overlap, since "we use cookies to
verify you are 18" should not be misfiled as a growth nag):

1. **`consent-banner-blocking`** (its own, lower-severity finding type) —
   class/id/visible text contains consent/legal vocabulary: `cookie`,
   `consent`, `gdpr`, `ccpa`, `privacy-notice`, `age-verif`, `age-gate`,
   `legal-notice`. Severity **low**, *unless* no dismiss control (a
   `<button>`/`<a>`/`<input>` inside the overlay, or an `aria-label`/text
   matching accept/agree/confirm/dismiss vocabulary) is reachable in the raw
   HTML, in which case **medium** (a consent banner a visitor cannot clear
   is a worse problem than one that merely exists). `suggested_action` is
   restricted to minimizing friction and scroll-lock duration — narrowing
   the overlay to a slim banner instead of a full-viewport takeover,
   shortening or removing the `overflow:hidden` lock once a choice is made,
   ensuring the one-click accept is reachable before any other interaction —
   and must **never** recommend removing the notice itself.
2. **`interstitial_gate`** (unchanged name, reserved for everything else) —
   email capture, app-download nags, unrelated sign-up walls, and any other
   overlay whose vocabulary does not match consent/legal patterns. Severity
   **high** when the viewport is fully covered with scroll locked and no
   dismiss control is reachable in the raw HTML; **medium** when dismissible
   but still rendered before content. `suggested_action` for this
   classification may recommend removing the gate or deferring it (e.g. to
   an exit-intent trigger, or after a scroll/time threshold) — the advice
   the original draft gave, now correctly scoped to only the patterns where
   it is appropriate.

**Exact evidence strings:**
```
consent-banner-blocking (low):
2/8 sampled pages ship a full-viewport overlay in the initial HTML
(class="cookie-consent-banner", position:fixed, z-index:9999) with
<body style="overflow:hidden"> suppressing scroll until a choice is made.
A one-click "Accept" button (aria-label="Accept cookies") is reachable in
the same raw HTML. This is a legally-motivated consent gate, not a growth
interstitial - narrowing it to a slim non-blocking banner would reduce
friction without needing to remove it.

interstitial_gate (high):
3/8 sampled pages ship a full-viewport overlay in the initial HTML
(class="signup-modal", position:fixed, z-index:9999) with no dismiss
action reachable before it renders, and <body style="overflow:hidden">
suppressing scroll. A visitor arriving from an assistant citation sees
the interstitial, not the answer the citation promised.
```

**Belongs in:** `engagement-audit/scripts/checks/interstitial_gate.py`
(one module, one shared overlay detector, two classification branches so
the consent-vocabulary rule stays next to the code it protects).

---

### B. `no_site_search` — findability once landed, at scale

**Gap it closes:** this is the exact check `references/severity-rubric.md`
already assumes exists ("No site search on a 400-page catalogue"). Right now
nothing tests for it. A visitor deep-linked into a large catalogue or
knowledge base with no way to search has to rely entirely on navigation
depth and CTA links — both of which `navigation_depth.py` and `next_steps.py`
already show are unreliable on real sites.

**Detection approach:** across the shared crawl, look for a site-search entry
point — `<input type="search">`, a `<form role="search">`, or a form whose
visible label/placeholder matches `search` — on any sampled page (nav/header
templates repeat site-wide, so one hit anywhere is enough to clear the
site). If the site has more pages than a threshold (e.g. the crawl or
sitemap inventory exceeds ~50 URLs) and no such element is found anywhere,
flag it — the rubric's own reasoning is that search only becomes a real gap
at scale, not on a five-page brochure site.

**Exact evidence string:**
```
Sitemap inventory lists 412 URLs; 0/20 sampled pages contain a search
input, a <form role="search">, or a placeholder/label matching "search".
No site-search entry point was found anywhere in the crawl. Visitors
landing mid-catalogue from an assistant link have no way to look for
something else once the linked page doesn't match what they wanted.
```

**Severity:** medium (matches the rubric's own worked example).

**Belongs in:** `engagement-audit/scripts/checks/site_search.py`

---

### C. `search_state_persistence` and `chat_widget_persistence` — two distinct context-loss checks

**Revised after review.** `engagement-audit/SKILL.md`'s own description
names "context retention" as a failure mode in its own right, separate from
navigation depth and dead ends. The original draft folded chat-widget
session loss into the search-form-state check as one shared description,
which buries a real distinction: a lost search query costs a visitor one
re-typed word, while a chat widget that forgets an in-progress conversation
the moment the visitor clicks through to a second page can discard several
turns of context the visitor supplied — a materially worse loss, worth its
own evidence string and its own severity rather than a sub-bullet of the
search check. Split into two checks that share no detection code (a search
`<form>` and an embedded chat script are different DOM shapes) but live in
adjacent files for discoverability.

#### C1. `search_state_persistence` (site search only)

**Gap it closes:** the prompt's example of a widget that "loses context
between page loads," specifically for on-site search. The site *has* a
search entry point (detected by check B below), but its state isn't carried
anywhere durable, so a visitor who searches, clicks a result, then hits back
(or an assistant link opens a second page in the same session) finds the
search box empty and the results gone.

**Detection approach:** where a search form exists (from check B's
detection), inspect its `method`/`action`: a `GET` form with a `name`
attribute that would populate the URL query string (e.g. `?q=...`) encodes
its state in a bookmarkable, back-button-safe URL. A form with no `action`,
`method="post"`, or one wired only to a JS `fetch`/`onsubmit` handler (no
navigable URL ever contains the query) loses that state the moment the page
unloads.

**Exact evidence string:**
```
Site search form on 6/6 sampled pages has no `action` attribute and no
GET-method query parameter in the resulting URL (search is handled by an
inline JS submit handler only). Search state is not encoded anywhere a
browser back-button, reload, or shared link can recover it - a visitor
who searches on one page and follows a result loses their search when
they return.
```

**Severity:** medium. **Belongs in:**
`engagement-audit/scripts/checks/site_search.py` (same module as check B —
both read the same detected search element; B asks "does it exist," C1 asks
"does it survive navigation").

#### C2. `chat_widget_persistence` (embedded chat/assistant widgets)

**Gap it closes:** an embedded chat or AI-assistant widget (Intercom,
Drift, a custom support-chat script, an on-site AI concierge) that
reinitializes with a fresh, unkeyed session on every page load. A visitor
who starts a conversation on a landing page and then clicks an in-body link
to a second page finds the widget acting as if they are a stranger — the
distinct "no context retention" failure mode the SKILL.md description
names, and one an assistant-referred visitor is disproportionately likely
to hit, since they arrive mid-journey and are more likely to ask the widget
a question tied to the page they landed on.

**Detection approach:** identify chat-widget presence from common
signatures — a `<script>` tag whose `src` matches known widget-loader
domains/patterns (`widget.intercom.io`, `js.driftt.com`,
`embed.tawk.to`, a `data-widget`/`id="chat-widget"` container element, or a
generic fixed-position launcher button with `aria-label` containing "chat"
or "assistant") on two or more sampled pages. Where the same widget appears
on two or more crawled pages, check whether any session-identifying token
(a cookie set by the widget's domain, a `localStorage` key the widget's own
inline bootstrap script references, or a URL/query param it reads on init)
is referenced identically across those pages' raw HTML/inline scripts. No
identifiable session key referenced on any of the sampled pages carrying the
widget means the widget has no way to recognize a returning-within-session
visitor — it does not require executing the widget's own remote JS to
observe this, only that the bootstrap snippet actually shipped in the
page's HTML declares (or fails to declare) a persistence key.

**Exact evidence string:**
```
Chat widget (script src matches widget.intercom.io) is present on 5/5
sampled pages, but its inline bootstrap snippet passes no persisted
session key on any of them - no cookie, localStorage key, or URL param
referencing a prior session is read or written before the widget's own
remote script loads. A visitor who starts a conversation on one page and
follows an in-body link to another page arrives at a widget with no memory
of what they just asked.
```

**Severity:** medium (a real degradation of an on-site engagement
affordance the site chose to install, not a missing affordance — no widget
at all is out of scope for this check, since not every site needs one).
**Belongs in:** `engagement-audit/scripts/checks/chat_widget_persistence.py`
(separate file from `site_search.py` since the detection target, evidence
shape, and severity rationale are unrelated to search).

---

### D. `visible_wayfinding` — breadcrumbs/wayfinding a human can actually see

**Revised after review — DOM mode and cross-skill rule added.**

**Runs against:** the DOM already sitting in `crawl_result.pages[url].soup` —
**raw HTML by default, the Playwright-rendered DOM when `--render` was
used**, exactly like every other engagement-audit check (none of them fetch
independently; they all read whatever `crawl_result` already holds, which
`audit-orchestrator` swaps to the rendered version in-place after a
`--render` pass — see `common/js_renderer.py` and
`audit-orchestrator/scripts/run.py`'s `_render_and_overwrite`). This check
does not add a new fetch or a new render pass of its own.

**Gap it closes:** `orientation.py`'s existing breadcrumb check only looks
for `BreadcrumbList` **JSON-LD** — a machine-readable signal aimed at search
engines, invisible to a human visitor. A site can pass that check by
shipping JSON-LD with no corresponding on-page breadcrumb trail at all,
which is exactly the "no breadcrumbs/wayfinding" failure the prompt names,
just not the version the current check can see.

**Detection approach:** independent of JSON-LD, scan the DOM of pages at
click-depth ≥2 for a visible breadcrumb pattern: a `<nav
aria-label="breadcrumb">`, an element with a class/id containing
`breadcrumb`, or a `>`/`/`-separated chain of anchor links near the top of
`<main>`/`<article>`. Report a template-majority gap the same way
`dead_ends.py` already does.

**Cross-skill rule (closes the false-positive risk named in review):** a
raw-HTML pass cannot tell "this template really ships no breadcrumb trail"
apart from "this template's breadcrumb, like its content, is injected by
client-side JS and just hasn't run yet" — and `crawl-render-audit` already
has a check for exactly that second condition. So before scoring a
template, this check consults
`common.render_gap.render_gapped_templates()` (built from
`crawl-render-audit`'s `render_gap`/`js_dependent_content` findings for the
same crawl — see `references/cross-skill-render-gap.md`, added to both
skills). For a template in that set:
- If `crawl_result.rendered` is `True` (a `--render` pass already
  happened), the check runs normally — it is now reading the same rendered
  DOM `js_dependent_content` used, so a "no breadcrumb" verdict is
  independent evidence, not a re-statement of the render gap.
- If `crawl_result.rendered` is `False`, the check does **not** raise its
  normal medium-severity finding for that template. It instead emits a
  single **`info`**-severity finding stating the evidence is insufficient
  and naming the render-gap finding it defers to (this is the
  "downgrade to INSUFFICIENT_EVIDENCE" outcome — implemented as the
  severity tier `references/severity-rubric.md` already reserves for "a
  limit on what could be verified," rather than inventing a new tier
  outside the schema). No medium-severity `visible_wayfinding` finding and
  no duplicate root-cause finding both fire for that template.

**Exact evidence strings:**
```
(normal finding, template has no open render gap, or --render was used)
5/5 sampled pages on template /product/ (click-depth >= 2) have no
visible breadcrumb trail in the DOM - no <nav aria-label="breadcrumb">,
no .breadcrumb-class element, and no visible Home > Category > Product
chain near the top of the page. (JSON-LD BreadcrumbList is present, so
this is invisible to a human visitor even though the earlier orientation
check reports the site-wide markup as covered.)

(deferred finding, template /product/ already has an open render-gap
finding and no --render pass was performed)
Template /product/ has an open crawl-render-audit finding ("Render gap on
template /product/: raw HTML carries little readable text") on the same
raw HTML this check would otherwise scan for a breadcrumb trail. Whether
a visible breadcrumb exists cannot be established until that template is
re-audited with --render; no separate visible_wayfinding finding is
raised for /product/ to avoid double-counting the same missing-content
root cause. See F-0xx for the underlying render-gap finding.
```

**Severity:** medium for the normal finding (a stronger visitor-facing
signal than the JSON-LD-only low-severity check in `orientation.py`, fired
per-template rather than site-wide); **info** for the deferred case.

**Belongs in:** `engagement-audit/scripts/checks/visible_wayfinding.py`

---

### E. `content_end_orphaning` — dead-end long-form pages with no related/next content

**Revised after review — DOM mode and cross-skill rule added.**

**Runs against:** the same DOM contract as D — raw HTML by default,
rendered DOM after `--render`, no independent fetch.

**Gap it closes:** `dead_ends.py` only counts *total* internal links per
page (threshold 5) — a page with a normal header/footer nav trivially clears
that bar even if the article body itself ends with nothing: no "related
posts," no "read next," no "you might also like." A reader who finishes the
content the assistant linked them to and finds only global chrome, not an
on-topic next step, is a distinct and common on-site bounce pattern that
`dead_ends.py`'s link-count threshold cannot see.

**Detection approach:** on long-form templates (word_count above a
threshold, e.g. article/blog/guide pages identified the same way
`fact_explicitness.py` already segments by template), locate the last
content block (`<article>`/`<main>` end, or the last `<p>` in the DOM) and
count links appearing *after* it or inside a sibling "related content"
region, excluding links already counted as global nav/footer (same nav/
footer detection `dead_ends.py` implicitly relies on via `internal_links`).
Flag templates where zero sampled pages have any such post-content link.

**Cross-skill rule:** identical to D's. A template flagged by
`render_gap`/`js_dependent_content` is the textbook case where "no related
content after the last paragraph" is meaningless on raw HTML — if the
related-content module is itself injected by the same client-side JS that
`render_gap` already found the page depends on, this check would otherwise
manufacture a second finding for one root cause (this is precisely the
`related-content-module-is-js-injected-only` fixture added to
`tests/false-positive-suite/` — see the test plan below). The same
`render_gapped_templates()` lookup applies: normal medium-severity finding
when the template has no open render gap or `crawl_result.rendered` is
`True`; a single `info`-severity deferral finding, naming the render-gap
finding it stands down for, when the template has an open render gap and no
`--render` pass was performed.

**Exact evidence strings:**
```
(normal finding)
4/6 sampled pages on template /blog/ have zero links appearing after the
last paragraph of body content - no "related posts," "read next," or
"you might also like" module. Only the site-wide header/footer
navigation (7 links) follows the article. A reader who finishes this
page has no on-topic path forward, only a way back to the homepage.

(deferred finding)
Template /blog/ has an open crawl-render-audit finding ("Content is
assembled client-side: raw HTML is empty, rendered HTML is full") that
already covers this raw HTML. Whether a related-content module exists
cannot be established until this template is re-audited with --render;
no separate content_end_orphaning finding is raised for /blog/ to avoid
double-counting the same missing-content root cause. See F-0xx for the
underlying finding.
```

**Severity:** medium for the normal finding; **info** for the deferred
case.

**Belongs in:** `engagement-audit/scripts/checks/content_end_orphaning.py`

---

### Cross-skill dedup rule (D and E), and what the entrypoint can key on

Both D and E depend on a fact only `crawl-render-audit` computes: which
templates already have an open `render_gap` or `js_dependent_content`
finding. That lookup is implemented once, in
`common/render_gap.py::render_gapped_templates(discoverability_findings,
crawl_result)`, so neither skill duplicates the other's finding-parsing
logic. `audit-orchestrator` (the only caller that has both skills' findings
in hand at once, since it dispatches `crawl-render-audit` before
`engagement-audit`) computes the set after running `crawl-render-audit` and
passes it into `engagement-audit.run_checks(..., render_gapped_templates=...)`.
Both skills' `references/` gain a short `cross-skill-render-gap.md` stating
this contract, so a future change to either skill's finding titles has a
documented place to update the parsing rule, and so the orchestrator's
existing `(source_skill, title)` dedup — which cannot key on this, since the
two findings have different titles and source skills by design — has a
written rule to point to instead of an undocumented implicit assumption.

---

## 4. Summary after revision

The review split three of the five original proposals to close the risks
raised (A into two classifications, C into two independent checks), so the
five proposals now implement **seven** distinct check functions:

| Proposal | Check(s) it now implements | File |
|---|---|---|
| A | `interstitial_gate`, `consent_banner_blocking` | `checks/interstitial_gate.py` |
| B | `no_site_search` | `checks/site_search.py` |
| C | `search_state_persistence`, `chat_widget_persistence` | `checks/site_search.py`, `checks/chat_widget_persistence.py` |
| D | `visible_wayfinding` | `checks/visible_wayfinding.py` |
| E | `content_end_orphaning` | `checks/content_end_orphaning.py` |

| Category | Before | After |
|---|---|---|
| Off-site discoverability | 11 | 11 |
| On-site engagement | 4 | 11 |
| Ratio | 2.75 : 1 | 1 : 1 |

This brings engagement to parity with discoverability without touching any
of the existing 11 checks, closing the gap the prompt asked about while
keeping every new check inside the existing evidence/severity conventions
(`common.schema.Finding`, `SuggestedAction`, the `report-schema.json` shape,
and the "observation not conclusion" evidence bar from
`references/severity-rubric.md`), and closing the three specific
false-positive risks raised in review: a legally-required consent banner no
longer gets told to remove itself, a JS-injected related-content module or
breadcrumb trail no longer produces a duplicate finding alongside the
render-gap finding that already explains it, and a lost chat conversation is
no longer described as if it were the same problem as a lost search query.

**Implemented in this revision** — see `engagement-audit/SKILL.md` for the
updated procedure, `engagement-audit/references/cross-skill-render-gap.md`
and `crawl-render-audit/references/cross-skill-render-gap.md` for the dedup
contract, and `tests/false-positive-suite/` for the fixture coverage of all
three revised risks.
