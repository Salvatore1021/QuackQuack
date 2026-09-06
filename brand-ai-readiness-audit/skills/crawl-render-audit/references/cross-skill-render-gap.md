# Cross-skill rule: this skill's render-gap findings are a dependency

`engagement-audit`'s `visible_wayfinding` and `content_end_orphaning` checks
defer to this skill's `render_gap`/`js_dependent_content` findings rather
than raising a duplicate finding when a template's raw HTML is already a
known JS shell - see
`skills/engagement-audit/references/cross-skill-render-gap.md` for the full
rule and rationale. This file records the half of the contract that lives
on this side: what `engagement-audit` (via `common/render_gap.py`) actually
reads from this skill's output.

## What is read, and why it must stay stable

`common.render_gap.render_gapped_templates()` parses three things off every
`Finding` this skill emits, all of them already-public fields
(`Finding.source_skill`, `Finding.title`, `Finding.affected_urls` - see
`common/schema.py`):

| This skill's finding | Title matched verbatim | Scope |
|---|---|---|
| `render_gap.py`, critical (site-wide) | `"Site-wide render gap: raw HTML carries almost no readable text on any sampled page"` | every known template |
| `js_dependent_content.py` | `"Content is assembled client-side: raw HTML is empty, rendered HTML is full"` | every known template |
| `render_gap.py`, per-template | `f"Render gap on template {template}: raw HTML carries little readable text"` | the named template, resolved via `affected_urls` |

If either check's title text changes, `common/render_gap.py`'s
`_SITE_WIDE_TITLES` / `_TEMPLATE_TITLE_PREFIX` constants must be updated in
the same change - otherwise `engagement-audit` silently stops deferring and
the duplicate-finding risk this rule exists to prevent comes back with no
error to signal it. There is a test for this coupling in
`tests/false-positive-suite/` (the JS-shell fixture) precisely so a title
change without updating the parser fails a test rather than shipping
silently.

## No new capability introduced

This skill does not read `engagement-audit`'s output and does not change
behavior based on it - the dependency is one-directional. This file exists
so a future change to a finding title here has a documented place noting
that it is read elsewhere, not to describe any new check in this skill.
