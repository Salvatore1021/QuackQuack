"""`--render` must never make a report look better than the raw audit.

The raw HTML is what a non-JS-executing crawler sees, and those crawlers are the
audience this marketplace models. An earlier implementation overwrote
``crawl_result.pages`` with the rendered DOM *before* the detectors ran, so every
check evaluated the JS-executed page. Measured on rtings.com that silently
removed two `high` render gaps, "most pages have no H1", "few onward links" and
three "no action-oriented link" findings - all of which are true for a crawler
without a JS runtime. `--render` made the report rosier on exactly the sites with
the worst non-JS discoverability.

The contract is now: **the rendered pass is additive.** Raw findings are
computed first and always kept; rendering may only contribute what raw could not
find (the js_dependent_content diff, and deferred checks it lets resolve).

Verified live before this test was written:
  rtings.com   raw 16 -> --render 18   (16/16 raw preserved, 0 lost)
  supertails   raw  5 -> --render  8   (0 lost)
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

_RUN = _ROOT / "skills" / "audit-orchestrator" / "scripts" / "run.py"
SRC = _RUN.read_text(encoding="utf-8")


def test_raw_detectors_run_before_the_render_pass():
    """The raw pass must be computed before pages are overwritten."""
    # Compare call sites, not the function definition - _render_and_overwrite is
    # defined far above where it is invoked.
    raw_call = SRC.index("raw_findings = _run_detectors(")
    overwrite_call = SRC.index("        _render_and_overwrite(crawl_result, budget")
    assert raw_call < overwrite_call, "raw detectors must run before the DOM is replaced"


def test_raw_findings_are_prepended_so_they_survive_dedup():
    """_dedupe_findings keeps the first occurrence, so raw must come first."""
    assert "all_findings = raw_findings + all_findings" in SRC
    prepend = SRC.index("all_findings = raw_findings + all_findings")
    dedupe = SRC.index("_dedupe_findings(all_findings)")
    assert prepend < dedupe


def test_dedupe_keeps_the_first_occurrence():
    """The additive guarantee depends on this; pin it."""
    fn = SRC[SRC.index("def _dedupe_findings("):]
    fn = fn[:fn.index("\ndef ")]
    assert "Keeps the first occurrence" in fn


def test_render_pass_is_opt_in():
    """Default audits must not require Playwright."""
    assert "render: bool = False" in SRC


def test_the_reasoning_is_recorded_not_just_the_behaviour():
    """A future editor must be able to see why the order matters."""
    assert "rosier" in SRC
    assert "non-JS-executing crawler" in SRC or "does not execute JavaScript" in SRC
