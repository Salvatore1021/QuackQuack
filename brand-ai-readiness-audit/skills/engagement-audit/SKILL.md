---
name: engagement-audit
description: Detects why visitors arriving mid-journey from an AI assistant do
  not stay — weak orientation, excessive navigation depth, dead ends, and
  unclear next steps. Called by the audit-orchestrator entrypoint against a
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
`counter_start`. Standalone form is `python scripts/run.py <url>`.

## Procedure

Four checks run in a fixed order over the shared crawl.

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

## Output

A list of `Finding` objects, all categorised as `engagement` and sourced from
`engagement-audit`. Standalone `run.py` emits a full `Report` with a
`coverage` block.

## Guardrails

Same as the marketplace: `GET`-only, per-hop robots enforcement, size-capped
responses, shared budget. This skill introduces no new network capability;
every measurement comes from the shared crawl.
