# Cross-skill rule: deferring to an open render-gap finding

`visible_wayfinding` and `content_end_orphaning` both read whatever DOM
`crawl_result.pages[url].soup` already holds - raw HTML by default, the
Playwright-rendered DOM after a `--render` pass, exactly like every other
check in this skill. Neither performs its own fetch or render pass.

That shared contract creates one specific false-positive risk: if
`crawl-render-audit`'s `render_gap` or `js_dependent_content` check has
already found that an entire template's raw HTML is a JS shell, then "no
visible breadcrumb" or "no related-content links" observed on that same raw
HTML is not independent evidence of an engagement defect - it is the same
missing-content root cause, restated. Left unhandled, one audit would
produce two findings (one per skill) that a reader has to manually connect
before understanding there is only one problem to fix.

## The rule

Before scoring a template, `visible_wayfinding` and `content_end_orphaning`
each consult `common.render_gap.render_gapped_templates(discoverability_findings,
crawl_result)`, which returns `{template: finding_title}` for every template
crawl-render-audit already flagged via:

- the site-wide `render_gap` finding ("Site-wide render gap: raw HTML
  carries almost no readable text on any sampled page") - applies to every
  known template;
- the site-wide `js_dependent_content` finding ("Content is assembled
  client-side: raw HTML is empty, rendered HTML is full") - applies to
  every known template;
- a per-template `render_gap` finding ("Render gap on template {template}:
  raw HTML carries little readable text") - applies to that template only,
  resolved via the finding's `affected_urls` mapped through
  `crawl_result.templates`.

For a template present in that mapping:

- If `crawl_result.rendered` is `True` (a `--render` pass already replaced
  `crawl_result.pages` with the rendered DOM - see
  `common/js_renderer.py` and `audit-orchestrator/scripts/run.py`'s
  `_render_and_overwrite`), the check runs **normally**. It is now reading
  the same rendered DOM `js_dependent_content` used, so a "no breadcrumb" or
  "no related content" verdict is independent evidence, not a restatement.
- If `crawl_result.rendered` is `False`, the check does **not** raise its
  normal medium-severity finding for that template. It instead emits a
  single `info`-severity finding naming the exact crawl-render-audit finding
  title it defers to, so the report still discloses the scope limit (per
  `references/severity-rubric.md`'s definition of `info`: "a limit on what
  could be verified") without duplicating the root cause.

This only applies to a *whole-template* render gap. A page whose main body
is server-rendered but whose related-content widget alone depends on
client-side JS is a different, non-duplicate observation - crawl-render-audit
would not have flagged that template at all, so `content_end_orphaning`
scores it normally. "The related-content module on this page is
JS-injected" is real, useful evidence about what a non-JS-executing
assistant fetcher sees, not a false positive, whenever it is not also
already said (in different words) by an open render-gap finding for the
same template.

## Why this lives in `common/`, not duplicated per skill

`common/render_gap.py::render_gapped_templates()` is implemented once and
imported by both the engagement checks and (for wiring) `audit-orchestrator`.
It reads only `Finding.source_skill`, `Finding.title`, and
`Finding.affected_urls` - fields every skill already emits - so neither
skill depends on the other's internals, only on this documented title
contract. If `crawl-render-audit`'s finding titles ever change, this file
(and its twin at
`skills/crawl-render-audit/references/cross-skill-render-gap.md`) is the
place to update the parsing rule.

## Why the orchestrator's `(source_skill, title)` dedup cannot do this instead

`audit-orchestrator`'s existing dedup keys on `(source_skill, title)` (see
`audit-orchestrator/scripts/run.py::_dedupe_findings`), which catches two
skills coincidentally raising byte-identical findings. It cannot catch this
case: a `crawl-render-audit` render-gap finding and an `engagement-audit`
wayfinding/content finding have different `source_skill` and different
`title` by design - they describe the same root cause from two different
angles. That is exactly why the deferral has to happen *before* a finding is
constructed (inside the engagement checks, using `render_gapped_templates`),
not after, in the orchestrator's post-hoc dedup pass.

## Standalone use

`engagement-audit/scripts/run.py` invoked directly
(`python scripts/run.py <url>`) has no access to crawl-render-audit's
findings, so it always passes an empty mapping to
`visible_wayfinding`/`content_end_orphaning` - both checks run at full
strength with no deferral, which is the correct default for a truly
standalone audit that never ran crawl-render-audit at all.
