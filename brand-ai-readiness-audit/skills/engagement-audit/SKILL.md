---
name: engagement-audit
description: Detects why visitors arriving mid-journey from an AI assistant do
  not stay — weak orientation, excessive navigation depth, dead ends, unclear
  next steps, blocking interstitials, missing or non-persistent site search,
  chat widgets with no session memory, invisible wayfinding, and dead-end
  long-form content. Called by the audit-orchestrator entrypoint against a
  shared CrawlResult; can also run standalone. Every finding carries evidence
  and severity; the skill never modifies the site.
license: MIT
allowed-tools:
  - bash    # invokes python scripts/run.py <url> for standalone use
---

# engagement-audit

An AI assistant deep-links a visitor straight to a product page or an article,
skipping the entire funnel that a first-time visitor would normally walk. If
that landing page is disorienting or offers no next step, the visit ends there.
This skill covers the on-site half of the Round-2 problem.

## When to use

- The audit-orchestrator dispatches this skill against every audit's shared
  crawl.
- A caller wants a standalone engagement audit (orientation + depth + CTAs)
  and does not need discoverability signals.

## Inputs

Same as `crawl-render-audit`: `crawl_result`, `sitemap`, `fetcher`, optional
`counter_start`. Additionally accepts optional `render_gapped_templates`
(a `{template: finding_title}` mapping from `common.render_gap`, see
`references/cross-skill-render-gap.md`) — supplied by `audit-orchestrator`
after it runs `crawl-render-audit`, empty by default for standalone use.
Standalone form is `python scripts/run.py <url>`.

## Procedure

Ten checks run in a fixed order over the shared crawl.

1. **`orientation`** (`scripts/checks/orientation.py`)
   - **medium** — majority of fetched pages carry no `<h1>` (no top-level
     anchor for a deep-linked reader).
   - **medium** — different pages share the same `<title>` (a browser tab,
     search result, or assistant citation cannot distinguish them).
   - **low** — no `BreadcrumbList` JSON-LD anywhere (deep-linked visitors
     cannot see where in the site they landed).

2. **`navigation_depth`** (`scripts/checks/navigation_depth.py`)
   - **medium** — a template is only reachable at click depth ≥ 3 from the
     homepage. Sitemap-only URLs (depth -1) are excluded because seed-relative
     depth does not apply to them.

3. **`dead_ends`** (`scripts/checks/dead_ends.py`)
   - **medium** — a template-majority of pages ships fewer than 5 internal
     links each. Real headers and footers produce more than that, so a page
     below the threshold has either lost its chrome or was never given one.

4. **`next_steps`** (`scripts/checks/next_steps.py`)
   - **medium** — a template has **zero** pages whose visible anchor text
     matches any of `CTA_PHRASES` (buy, shop, book, order, contact, subscribe,
     sign up, get started, learn more, request demo, etc). Visitors have
     links to click but nothing that reads as a next step.

5. **`interstitial_gate`** (`scripts/checks/interstitial_gate.py`) — one
   shared overlay detector (`position: fixed`/`absolute` + overlay
   vocabulary in class/id), routed into two classifications so a
   legally-motivated banner is never told to remove itself:
   - **`interstitial_gate`** (non-consent: email capture, app nags,
     unrelated sign-up walls) — **high** when the viewport is fully covered,
     scroll is locked, and no dismiss control is reachable; **medium** when
     dismissible but still rendered before content. `suggested_action` may
     recommend removing or deferring the gate.
   - **`consent-banner-blocking`** (cookie/consent/gdpr/ccpa/age-verification
     vocabulary) — **low** when a one-click accept/dismiss control is
     reachable in the same HTML; **medium** when it is not. `suggested_action`
     is restricted to minimizing friction and scroll-lock duration and must
     never recommend removing the notice.

6. **`no_site_search`** (`scripts/checks/site_search.py`)
   - **medium** — known inventory (crawl universe or sitemap, whichever is
     larger) exceeds 50 URLs and no sampled page contains a search input,
     `form[role=search]`, or a placeholder/label/name matching "search".
     Below that scale, absence of site search is not scored — most small
     sites navigate fine without one.

7. **`search_state_persistence`** (`scripts/checks/site_search.py`)
   - **medium** — a site-search widget exists (per check 6's detection) but
     every sampled page carrying one submits via POST, via a form with no
     named field, or via a bare JS-only input with no enclosing form — so no
     GET-method query string ever encodes the search in a navigable URL.
     Back button, reload, and shared links cannot recover the search.

8. **`chat_widget_persistence`** (`scripts/checks/chat_widget_persistence.py`)
   - **medium** — an embedded chat/assistant widget (recognised vendor
     script `src`, or generic chat-launcher vocabulary) is present on
     sampled pages, but no session-identifying token (cookie, localStorage
     key, or URL param referencing a prior session) is referenced in the
     page's own inline bootstrap script on every page carrying it. A
     distinct failure from 7 — a lost chat conversation can discard several
     turns of context, not just one re-typed query.

9. **`visible_wayfinding`** (`scripts/checks/visible_wayfinding.py`)
   - **medium** — a template-majority of pages at click-depth ≥ 2 has no
     *visible* breadcrumb trail (`<nav aria-label="breadcrumb">`, a
     `.breadcrumb`-class element, or `BreadcrumbList` microdata) — independent
     of check 1's JSON-LD-only signal, which a human visitor never sees.
   - **info** — deferred instead of the above when the template already has
     an open `render_gap`/`js_dependent_content` finding from
     `crawl-render-audit` and no `--render` pass was performed (see
     `references/cross-skill-render-gap.md`): raw-HTML evidence cannot
     distinguish "no breadcrumb" from "breadcrumb not yet rendered."

10. **`content_end_orphaning`** (`scripts/checks/content_end_orphaning.py`)
    - **medium** — a template-majority of long-form pages (word_count ≥ 400)
      has zero links inside `<main>`/`<article>` after the last paragraph —
      no related-posts, read-next, or "you might also like" module, distinct
      from check 3's total-link-count threshold.
      A raise to `high` was tried on cohort #1 evidence (7/7 ignored vs 2/5
      cited, p = 0.046) and **reverted** when cohort #2 failed to replicate
      it (8/10 vs 5/9, p = 0.259). See `research/findings.md`, Finding 11.
    - **info** — same deferral as check 9, for the same reason.

## Output

A list of `Finding` objects, all categorised as `engagement` and sourced from
`engagement-audit`. Standalone `run.py` emits a full `Report` with a
`coverage` block.

See `references/confidence-notes.md` for how sure we are that fixing each of
the checks above actually produces the claimed benefit (separate from
severity) — several rest on established UX research, others (e.g. the chat
widget check's own disclosed static-approximation limit) are unverified.

## Field evidence

Why these checks are scoped the way they are — assistants deep-link to
articles, not storefronts — and the severity raise that was tried and reverted
when it failed replication, are in
[`references/field-evidence.md`](references/field-evidence.md).

## Guardrails

Same as the marketplace: `GET`-only, per-hop robots enforcement, size-capped
responses, shared budget. This skill introduces no new network capability;
every measurement comes from the shared crawl.
