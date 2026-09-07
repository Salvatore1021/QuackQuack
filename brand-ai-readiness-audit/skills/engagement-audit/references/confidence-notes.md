# Confidence notes: engagement-audit

Applies the four-tier confidence framework from
`../../audit-orchestrator/references/severity-rubric.md` ("Confidence in the
underlying mechanism") to every check in this skill's `SKILL.md` Procedure
section. Numbering matches that section exactly. This label is separate from
severity and changes nothing about whether or how a check fires — see the
rubric for why the two axes are kept apart.

---

## 1. `orientation`

- **medium — majority of pages carry no `<h1>`: moderate evidence.**
  Single-clear-H1-as-topic-anchor is well-established web-usability
  guidance; correlational with reader clarity, not a guarantee for any
  individual visitor.
- **medium — duplicate `<title>` across pages: moderate evidence.**
  Guaranteed true for how browsers render identical `<title>` text in tabs
  and how search engines display it verbatim in results. Whether a specific
  AI assistant's citation UI also surfaces the raw `<title>` (versus its own
  generated summary) is not confirmed per vendor, which is why this sits at
  moderate rather than strong.
- **low — no `BreadcrumbList` JSON-LD anywhere: weak/contested evidence.**
  Two things worth separating here. First, this check's own line ("no
  BreadcrumbList JSON-LD anywhere... deep-linked visitors cannot see where
  in the site they landed") describes only what it actually measures — the
  machine-readable signal — and check 9 (`visible_wayfinding`) is what
  covers whether a human-visible breadcrumb trail exists independently; the
  evidence string this check emits at runtime already makes that scope
  explicit and cross-references check 9. Second, the underlying idea that
  machine-readable breadcrumbs specifically help AI-assistant orientation
  (versus just Google's breadcrumb rich-result UI, which is well documented)
  is popular, unconfirmed-for-assistants advice.

## 2. `navigation_depth`

- **medium — template reachable only at click depth ≥ 3: moderate
  evidence.** Click-depth correlating with lower engagement is long-
  established in web-analytics and UX research (the "three-click rule" has
  been debated and refined for two decades, but the general depth-hurts-
  findability correlation holds up in later studies) — real signal, no
  guaranteed causal mechanism for any individual visitor. The specific `≥ 3`
  threshold is this project's own chosen constant, not independently
  validated against a broader corpus.

## 3. `dead_ends`

- **medium — template-majority averaging fewer than 5 internal links:
  moderate evidence.** Same UX-correlational reasoning as `navigation_depth`
  above. The specific 5-link threshold is this project's own heuristic
  constant.

## 4. `next_steps`

- **medium — template has zero pages with a CTA-phrase match: moderate
  evidence.** The underlying principle (a visible, clearly-labeled next
  action increases the odds a visitor takes it) is well established in
  conversion-optimization practice. Separately, the `CTA_PHRASES` keyword
  list is a detection heuristic — its recall against real-world phrasing a
  human would recognize as a call-to-action has not been independently
  validated, which is a detection-precision question distinct from the
  underlying UX claim's confidence tier.

## 5. `interstitial_gate`

- **`interstitial_gate` (non-consent), high case — full-viewport, scroll-
  locked, no dismiss control reachable: strong evidence.** A human visitor
  (or any consumer that must interact with the page to proceed) structurally
  cannot reach content blocked by an overlay with no reachable dismiss
  action and scroll disabled — this is an interaction-mechanics fact, not a
  convention.
- **`interstitial_gate`, medium case — dismissible but rendered before
  content: moderate evidence.** Real friction, but a visitor who notices and
  uses the dismiss control still reaches the content, so the claim is softer
  than the high case.
- **`consent-banner-blocking`, low/medium — same overlay mechanism: strong
  evidence for the blocking claim** (identical mechanics to the case above);
  the `suggested_action` here is friction-minimization only, which is a
  compliance-driven recommendation rather than a discoverability/engagement
  benefit claim, so no separate confidence label applies to it.

## 6. `no_site_search`

- **medium — inventory > 50 URLs, no search widget found: moderate
  evidence.** Site search mattering at catalogue scale is well documented in
  usability research (e.g. Nielsen Norman Group's long-running work on site
  search). The specific 50-URL threshold is this project's own unvalidated
  constant, not sourced from that research.

## 7. `search_state_persistence`

- **medium — no GET-encoded query field on any search widget: moderate
  evidence.** The HTTP/URL mechanics are certain: a POST-only or unnamed-
  field form leaves no query string a browser can restore via back button,
  reload, or a shared link. What softens this from strong to moderate: some
  browsers' back-forward cache can restore POST'd form state anyway, so the
  practical, visitor-facing consequence is not guaranteed in every browser.

## 8. `chat_widget_persistence`

- **medium — no session-identifying token in the page's inline bootstrap
  script: UNVERIFIED — needs field check.** The check's own module docstring
  already discloses this is "necessarily a static approximation" that
  "cannot observe the widget's actual runtime behaviour" — it infers
  persistence from whether a session token is referenced in inline HTML
  before the vendor's remote script loads. A widget could still persist a
  session through a mechanism this static scan cannot see (e.g., a token set
  entirely by code inside the remote script after it loads, or server-side
  session cookies not visible in any client-side script). This is worth an
  actual browser-session field check against a real widget rather than
  trusting the static inference.

## 9. `visible_wayfinding`

- **medium — no visible breadcrumb at click-depth ≥ 2: moderate evidence.**
  Same UX-correlational reasoning as `orientation` and `navigation_depth`
  above.
- **`info` deferral to an open render-gap finding:** not a benefit claim —
  this is a scope-limit disclosure (raw HTML cannot distinguish "no
  breadcrumb" from "breadcrumb not yet rendered"), already fully hedged in
  its own evidence text. No confidence label applies.

## 10. `content_end_orphaning`

- **medium — long-form template with no related/next-content links:
  moderate evidence.** Related-content modules are near-universal practice
  on content-heavy sites and a well-established content-strategy
  recommendation; correlational with continued engagement, not a guaranteed
  outcome for any individual reader.
- **`info` deferral to an open render-gap finding:** same as check 9 — a
  scope-limit disclosure, not a benefit claim. No confidence label applies.
