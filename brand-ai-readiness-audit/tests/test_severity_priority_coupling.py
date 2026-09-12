"""Every Finding constructed anywhere must carry a priority consistent with its
severity, or state a reason in details.

Regression for a real break: raising content_end_orphaning's severity from
`medium` to `high` changed `severity=` but missed the `priority=` twenty lines
below it. Unit tests passed - the check's own test asserted only severity - and
the audit then crashed at report-serialisation time on every site that tripped
the check, taking down a whole cohort run.

This scans the check sources for the coupling rather than relying on each
check's own test to remember, and exercises the schema validator directly so
the rule is enforced at construction, not just at serialisation.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from common.schema import SEVERITY_TO_PRIORITY, Finding, SchemaError, SuggestedAction

CHECK_FILES = sorted(_ROOT.glob("skills/*/scripts/checks/*.py"))


def _finding_calls(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "Finding":
            yield node


def _literal_kw(call: ast.Call, name: str):
    for kw in call.keywords:
        if kw.arg == name and isinstance(kw.value, ast.Constant):
            return kw.value.value
    return None


@pytest.mark.parametrize("path", CHECK_FILES, ids=lambda p: p.name)
def test_literal_severity_and_priority_agree(path: Path):
    """Where both are string literals, they must match the rubric mapping.

    Checks that compute severity dynamically are skipped here - the schema
    validator covers those at runtime - but a hardcoded mismatch is exactly the
    bug this file exists to catch.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for call in _finding_calls(tree):
        severity = _literal_kw(call, "severity")
        if severity is None:
            continue
        action = next((kw.value for kw in call.keywords
                       if kw.arg == "suggested_action"
                       and isinstance(kw.value, ast.Call)), None)
        if action is None:
            continue
        priority = _literal_kw(action, "priority")
        details = _literal_kw(action, "details")
        if priority is None:
            continue
        expected = SEVERITY_TO_PRIORITY[severity]
        if priority != expected:
            assert details, (
                f"{path.name} line {call.lineno}: severity={severity!r} with "
                f"priority={priority!r} (rubric default {expected!r}) and no "
                f"details explaining the deviation"
            )


def test_schema_rejects_a_mismatch_without_a_stated_reason():
    with pytest.raises(SchemaError, match="deviates from the rubric default"):
        Finding(
            id="F-001", title="t", severity="high", evidence="e",
            suggested_action=SuggestedAction(summary="s", priority="medium"),
            category="engagement", source_skill="engagement-audit",
        ).validate("findings[0]")


def test_schema_accepts_the_rubric_default():
    Finding(
        id="F-001", title="t", severity="high", evidence="e",
        suggested_action=SuggestedAction(summary="s", priority="high"),
        category="engagement", source_skill="engagement-audit",
    ).validate("findings[0]")
