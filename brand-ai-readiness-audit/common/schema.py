"""Canonical data contract for the brand-ai-readiness-audit marketplace.

Every skill emits into these structures, and ``audit-orchestrator`` serialises
them into the final report. The authoritative JSON Schema lives beside the
entrypoint at ``skills/audit-orchestrator/references/report-schema.json``; this
module is its executable mirror.

Two definitions of one contract is a drift risk, accepted deliberately:

* The runtime validator here is hand-written and **dependency-free**, so the
  shipped artifact needs nothing beyond ``requests`` and ``beautifulsoup4``.
* ``tests/`` uses the dev-only ``jsonschema`` package to assert that this module
  and the JSON Schema still agree. That test is what stops the two drifting.

Three invariants are enforced structurally rather than by convention, because
each was a bug waiting to happen:

1. ``summary`` is **derived**, never authored. Counts cannot disagree with the
   arrays they count.
2. Output ordering is **deterministic**. Same evidence in, byte-identical JSON
   out (modulo ``audited_at``), which the rubric rewards.
3. Defects and proactive recommendations are **different types**. A
   recommendation has no ``severity`` field to misuse, so a non-problem cannot
   be smuggled into ``findings[]`` and inflate ``total_findings``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

__all__ = [
    "SchemaError",
    "SEVERITIES",
    "PRIORITIES",
    "EFFORTS",
    "CATEGORIES",
    "SOURCE_SKILLS",
    "SEVERITY_TO_PRIORITY",
    "SuggestedAction",
    "Finding",
    "Recommendation",
    "SkippedCheck",
    "SkippedResult",
    "Coverage",
    "Report",
]


# --------------------------------------------------------------------------
# Enumerations
# --------------------------------------------------------------------------

#: Severity tiers, most severe first. Order is load-bearing: it defines both the
#: comparison rank and the output sort order.
SEVERITIES: tuple[str, ...] = ("critical", "high", "medium", "low", "info")

#: Action priorities. Deliberately has no "info" tier - an action worth writing
#: down is worth doing.
PRIORITIES: tuple[str, ...] = ("critical", "high", "medium", "low")

#: How much work a suggested action needs. Orthogonal to priority: a critical
#: defect can have a quick-win fix (delete a line from robots.txt), and a low-
#: priority defect can be a platform-migration (renaming URLs across a site).
#: Optional on any action; when set, lets a reader triage across a long report.
EFFORTS: tuple[str, ...] = ("quick-win", "template-change", "platform-migration")

CATEGORIES: tuple[str, ...] = ("discoverability", "engagement")

SOURCE_SKILLS: tuple[str, ...] = (
    "crawl-render-audit",
    "freshness-corroboration",
    "engagement-audit",
    "audit-orchestrator",
)

#: Default severity -> priority mapping from ``references/severity-rubric.md``.
#: 1:1 except at ``info``, which has no priority counterpart.
SEVERITY_TO_PRIORITY: dict[str, str] = {
    "critical": "critical",
    "high": "high",
    "medium": "medium",
    "low": "low",
    "info": "low",
}

_SEVERITY_RANK = {name: i for i, name in enumerate(SEVERITIES)}
_PRIORITY_RANK = {name: i for i, name in enumerate(PRIORITIES)}

_FINDING_ID_RE = re.compile(r"^F-\d{3,}$")
_RECOMMENDATION_ID_RE = re.compile(r"^R-\d{3,}$")
_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


class SchemaError(ValueError):
    """Raised when a structure violates the report contract.

    Carries the dotted path to the offending field so a failure in one finding
    out of forty is immediately locatable.
    """


# --------------------------------------------------------------------------
# Validation helpers
# --------------------------------------------------------------------------

def _require_text(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SchemaError(f"{path}: expected a non-empty string, got {value!r}")
    return value


def _require_choice(value: Any, allowed: Iterable[str], path: str) -> str:
    allowed = tuple(allowed)
    if value not in allowed:
        raise SchemaError(f"{path}: expected one of {allowed}, got {value!r}")
    return value


def _require_pattern(value: Any, pattern: re.Pattern[str], path: str) -> str:
    _require_text(value, path)
    if not pattern.match(value):
        raise SchemaError(f"{path}: {value!r} does not match {pattern.pattern}")
    return value


def _reject_unknown(raw: dict[str, Any], allowed: Iterable[str], path: str) -> None:
    """Reject keys the contract does not define.

    ``report-schema.json`` sets ``additionalProperties: false`` everywhere. Without
    this, a typo'd or renamed key would be silently dropped here while failing
    JSON Schema validation - the two validators disagreeing is exactly the drift
    the dual definition is supposed to avoid.
    """
    unknown = sorted(set(raw) - set(allowed))
    if unknown:
        raise SchemaError(f"{path}: unknown field(s) {unknown}")


# --------------------------------------------------------------------------
# Leaf structures
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class SuggestedAction:
    """What to change, and how urgently.

    ``summary`` is the imperative one-liner a non-expert acts on; ``details``
    carries the specific markup, header or structural change when it helps.
    ``effort`` is orthogonal to ``priority``: it tells the reader whether the
    fix is minutes (``quick-win``), days per affected page type
    (``template-change``), or a wholesale infrastructure change
    (``platform-migration``).
    """

    summary: str
    priority: str
    details: Optional[str] = None
    effort: Optional[str] = None

    def validate(self, path: str = "suggested_action") -> None:
        _require_text(self.summary, f"{path}.summary")
        _require_choice(self.priority, PRIORITIES, f"{path}.priority")
        if self.details is not None:
            _require_text(self.details, f"{path}.details")
        if self.effort is not None:
            _require_choice(self.effort, EFFORTS, f"{path}.effort")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"summary": self.summary, "priority": self.priority}
        if self.details is not None:
            out["details"] = self.details
        if self.effort is not None:
            out["effort"] = self.effort
        return out

    @classmethod
    def from_dict(cls, raw: dict[str, Any], path: str = "suggested_action") -> "SuggestedAction":
        if not isinstance(raw, dict):
            raise SchemaError(f"{path}: expected an object, got {type(raw).__name__}")
        _reject_unknown(raw, ("summary", "priority", "details", "effort"), path)
        action = cls(
            summary=raw.get("summary"),  # type: ignore[arg-type]
            priority=raw.get("priority"),  # type: ignore[arg-type]
            details=raw.get("details"),
            effort=raw.get("effort"),
        )
        action.validate(path)
        return action


@dataclass(frozen=True)
class Finding:
    """A detected problem, backed by an observation.

    ``evidence`` must state what was *observed* in checkable terms - a ratio, a
    header value, a quoted snippet - not a restatement of ``title``. See
    ``references/severity-rubric.md`` for the evidence bar per tier.
    """

    id: str
    title: str
    severity: str
    evidence: str
    suggested_action: SuggestedAction
    category: str
    source_skill: str
    affected_urls: tuple[str, ...] = ()

    def validate(self, path: Optional[str] = None) -> None:
        path = path or f"findings[{self.id}]"
        _require_pattern(self.id, _FINDING_ID_RE, f"{path}.id")
        _require_text(self.title, f"{path}.title")
        _require_choice(self.severity, SEVERITIES, f"{path}.severity")
        _require_text(self.evidence, f"{path}.evidence")
        _require_choice(self.category, CATEGORIES, f"{path}.category")
        _require_choice(self.source_skill, SOURCE_SKILLS, f"{path}.source_skill")

        if not isinstance(self.suggested_action, SuggestedAction):
            raise SchemaError(f"{path}.suggested_action: expected a SuggestedAction")
        self.suggested_action.validate(f"{path}.suggested_action")

        # severity-rubric.md: the severity -> priority mapping is the default, and
        # deviating from it "requires a stated reason in suggested_action.details".
        # Enforced here rather than left to discipline - an unexplained deviation is
        # how a rubric quietly stops being the thing that decides priority.
        expected_priority = SEVERITY_TO_PRIORITY[self.severity]
        if self.suggested_action.priority != expected_priority:
            if not (self.suggested_action.details or "").strip():
                raise SchemaError(
                    f"{path}.suggested_action.priority: {self.suggested_action.priority!r} "
                    f"deviates from the rubric default {expected_priority!r} for severity "
                    f"{self.severity!r}; state the reason in suggested_action.details"
                )

        for i, url in enumerate(self.affected_urls):
            _require_text(url, f"{path}.affected_urls[{i}]")

    @property
    def rank(self) -> int:
        return _SEVERITY_RANK[self.severity]

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "title": self.title,
            "severity": self.severity,
            "evidence": self.evidence,
            "suggested_action": self.suggested_action.to_dict(),
            "category": self.category,
            "source_skill": self.source_skill,
        }
        if self.affected_urls:
            # Deduplicated and sorted. Sorted because crawl order must not leak into
            # the report and make two identical audits diff; deduplicated because a
            # URL counted twice inflates whatever sample the evidence cites.
            out["affected_urls"] = sorted(set(self.affected_urls))
        return out

    @classmethod
    def from_dict(cls, raw: dict[str, Any], path: str = "finding") -> "Finding":
        if not isinstance(raw, dict):
            raise SchemaError(f"{path}: expected an object, got {type(raw).__name__}")
        _reject_unknown(
            raw,
            ("id", "title", "severity", "evidence", "suggested_action",
             "category", "source_skill", "affected_urls"),
            path,
        )
        finding = cls(
            id=raw.get("id"),  # type: ignore[arg-type]
            title=raw.get("title"),  # type: ignore[arg-type]
            severity=raw.get("severity"),  # type: ignore[arg-type]
            evidence=raw.get("evidence"),  # type: ignore[arg-type]
            suggested_action=SuggestedAction.from_dict(
                raw.get("suggested_action", {}), f"{path}.suggested_action"
            ),
            category=raw.get("category"),  # type: ignore[arg-type]
            source_skill=raw.get("source_skill"),  # type: ignore[arg-type]
            affected_urls=tuple(raw.get("affected_urls", ()) or ()),
        )
        finding.validate(path)
        return finding


@dataclass(frozen=True)
class Recommendation:
    """A beyond-defect improvement.

    Structurally distinct from ``Finding``: it carries a ``rationale`` instead
    of ``evidence`` and has **no severity field at all**, because nothing is
    broken. That absence is the point - it makes "no problem found, but this
    would help" impossible to file as a problem.
    """

    id: str
    title: str
    rationale: str
    suggested_action: SuggestedAction
    category: str
    source_skill: str

    def validate(self, path: Optional[str] = None) -> None:
        path = path or f"proactive_recommendations[{self.id}]"
        _require_pattern(self.id, _RECOMMENDATION_ID_RE, f"{path}.id")
        _require_text(self.title, f"{path}.title")
        _require_text(self.rationale, f"{path}.rationale")
        _require_choice(self.category, CATEGORIES, f"{path}.category")
        _require_choice(self.source_skill, SOURCE_SKILLS, f"{path}.source_skill")

        if not isinstance(self.suggested_action, SuggestedAction):
            raise SchemaError(f"{path}.suggested_action: expected a SuggestedAction")
        self.suggested_action.validate(f"{path}.suggested_action")

    @property
    def rank(self) -> int:
        return _PRIORITY_RANK[self.suggested_action.priority]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "rationale": self.rationale,
            "suggested_action": self.suggested_action.to_dict(),
            "category": self.category,
            "source_skill": self.source_skill,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any], path: str = "recommendation") -> "Recommendation":
        if not isinstance(raw, dict):
            raise SchemaError(f"{path}: expected an object, got {type(raw).__name__}")
        _reject_unknown(
            raw,
            ("id", "title", "rationale", "suggested_action", "category", "source_skill"),
            path,
        )
        rec = cls(
            id=raw.get("id"),  # type: ignore[arg-type]
            title=raw.get("title"),  # type: ignore[arg-type]
            rationale=raw.get("rationale"),  # type: ignore[arg-type]
            suggested_action=SuggestedAction.from_dict(
                raw.get("suggested_action", {}), f"{path}.suggested_action"
            ),
            category=raw.get("category"),  # type: ignore[arg-type]
            source_skill=raw.get("source_skill"),  # type: ignore[arg-type]
        )
        rec.validate(path)
        return rec


@dataclass(frozen=True)
class SkippedCheck:
    """One check that did not run, and why."""

    check: str
    reason: str

    def validate(self, path: str = "coverage.checks_skipped[]") -> None:
        _require_text(self.check, f"{path}.check")
        _require_text(self.reason, f"{path}.reason")

    def to_dict(self) -> dict[str, Any]:
        return {"check": self.check, "reason": self.reason}

    @classmethod
    def from_dict(cls, raw: dict[str, Any], path: str = "coverage.checks_skipped[]") -> "SkippedCheck":
        if not isinstance(raw, dict):
            raise SchemaError(f"{path}: expected an object, got {type(raw).__name__}")
        _reject_unknown(raw, ("check", "reason"), path)
        skipped = cls(check=raw.get("check"), reason=raw.get("reason"))  # type: ignore[arg-type]
        skipped.validate(path)
        return skipped


@dataclass(frozen=True)
class SkippedResult:
    """One condition a check evaluated but could not resolve either way -
    ``INSUFFICIENT_EVIDENCE`` (see ``common/outcomes.py``), never silently
    dropped as if it had passed.

    Distinct from ``SkippedCheck``/``Coverage.checks_skipped``, which
    records a *whole check* that never ran at all (e.g. ``js_dependent_content``
    without a ``--render`` pass, or ``external_corroboration`` with no
    ``search_fn``). This records a check that DID run but could not reach a
    verdict for one specific condition, at one specific scope, within it -
    a page that timed out, a template with too small a sample, a condition
    that does not apply to what was crawled (no chat widget found at all).
    """

    check: str
    condition: str
    scope: str
    reason: str
    source_skill: str

    def validate(self, path: str = "skipped_checks[]") -> None:
        _require_text(self.check, f"{path}.check")
        _require_text(self.condition, f"{path}.condition")
        _require_text(self.scope, f"{path}.scope")
        _require_text(self.reason, f"{path}.reason")
        _require_choice(self.source_skill, SOURCE_SKILLS, f"{path}.source_skill")

    def to_dict(self) -> dict[str, Any]:
        return {
            "check": self.check,
            "condition": self.condition,
            "scope": self.scope,
            "reason": self.reason,
            "source_skill": self.source_skill,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any], path: str = "skipped_checks[]") -> "SkippedResult":
        if not isinstance(raw, dict):
            raise SchemaError(f"{path}: expected an object, got {type(raw).__name__}")
        _reject_unknown(raw, ("check", "condition", "scope", "reason", "source_skill"), path)
        result = cls(
            check=raw.get("check"),  # type: ignore[arg-type]
            condition=raw.get("condition"),  # type: ignore[arg-type]
            scope=raw.get("scope"),  # type: ignore[arg-type]
            reason=raw.get("reason"),  # type: ignore[arg-type]
            source_skill=raw.get("source_skill"),  # type: ignore[arg-type]
        )
        result.validate(path)
        return result


@dataclass
class Coverage:
    """Disclosed scope of the audit.

    Exists to close a specific false-negative hole: a report that omits a check
    without saying so implicitly claims that check found nothing. Anything the
    audit did not look at is recorded here with a reason.
    """

    checks_run: list[str] = field(default_factory=list)
    checks_skipped: list[SkippedCheck] = field(default_factory=list)
    pages_fetched: Optional[int] = None
    robots_disallowed_paths: Optional[int] = None
    elapsed_seconds: Optional[float] = None

    def skip(self, check: str, reason: str) -> None:
        """Record a check that did not run. Preferred over mutating the list."""
        self.checks_skipped.append(SkippedCheck(check=check, reason=reason))

    def validate(self, path: str = "coverage") -> None:
        for i, name in enumerate(self.checks_run):
            _require_text(name, f"{path}.checks_run[{i}]")
        for i, skipped in enumerate(self.checks_skipped):
            if not isinstance(skipped, SkippedCheck):
                raise SchemaError(f"{path}.checks_skipped[{i}]: expected a SkippedCheck")
            skipped.validate(f"{path}.checks_skipped[{i}]")

        for name, value in (
            ("pages_fetched", self.pages_fetched),
            ("robots_disallowed_paths", self.robots_disallowed_paths),
        ):
            if value is not None and (not isinstance(value, int) or value < 0):
                raise SchemaError(f"{path}.{name}: expected a non-negative integer, got {value!r}")

        if self.elapsed_seconds is not None:
            if not isinstance(self.elapsed_seconds, (int, float)) or self.elapsed_seconds < 0:
                raise SchemaError(
                    f"{path}.elapsed_seconds: expected a non-negative number, "
                    f"got {self.elapsed_seconds!r}"
                )

    def to_dict(self) -> dict[str, Any]:
        # Both lists are deduplicated: a check recorded twice would misrepresent what
        # the audit actually did, which is the one thing this block exists to get right.
        unique_skipped = {(s.check, s.reason): s for s in self.checks_skipped}
        out: dict[str, Any] = {
            "checks_run": sorted(set(self.checks_run)),
            "checks_skipped": [
                s.to_dict()
                for s in sorted(unique_skipped.values(), key=lambda s: (s.check, s.reason))
            ],
        }
        if self.pages_fetched is not None:
            out["pages_fetched"] = self.pages_fetched
        if self.robots_disallowed_paths is not None:
            out["robots_disallowed_paths"] = self.robots_disallowed_paths
        if self.elapsed_seconds is not None:
            out["elapsed_seconds"] = round(float(self.elapsed_seconds), 2)
        return out

    @classmethod
    def from_dict(cls, raw: dict[str, Any], path: str = "coverage") -> "Coverage":
        if not isinstance(raw, dict):
            raise SchemaError(f"{path}: expected an object, got {type(raw).__name__}")
        _reject_unknown(
            raw,
            ("checks_run", "checks_skipped", "pages_fetched",
             "robots_disallowed_paths", "elapsed_seconds"),
            path,
        )
        coverage = cls(
            checks_run=list(raw.get("checks_run", []) or []),
            checks_skipped=[
                SkippedCheck.from_dict(s, f"{path}.checks_skipped[{i}]")
                for i, s in enumerate(raw.get("checks_skipped", []) or [])
            ],
            pages_fetched=raw.get("pages_fetched"),
            robots_disallowed_paths=raw.get("robots_disallowed_paths"),
            elapsed_seconds=raw.get("elapsed_seconds"),
        )
        coverage.validate(path)
        return coverage


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------

@dataclass
class Report:
    """The single document the entrypoint emits.

    ``summary`` is not a field. It is computed from the arrays on every
    serialisation, so the counts cannot drift from what they count.
    """

    site: str
    audited_at: str
    findings: list[Finding] = field(default_factory=list)
    proactive_recommendations: list[Recommendation] = field(default_factory=list)
    coverage: Optional[Coverage] = None
    #: INSUFFICIENT_EVIDENCE outcomes from every check that ran (see
    #: common/outcomes.py). Distinct from coverage.checks_skipped - see
    #: SkippedResult's docstring for the difference.
    skipped_checks: list[SkippedResult] = field(default_factory=list)

    # -- construction helpers ---------------------------------------------

    @staticmethod
    def utc_now() -> str:
        """Current UTC time in the exact format the schema requires."""
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    @staticmethod
    def finding_id(n: int) -> str:
        """``1`` -> ``'F-001'``. Zero-padded to at least three digits."""
        return f"F-{n:03d}"

    @staticmethod
    def recommendation_id(n: int) -> str:
        """``1`` -> ``'R-001'``."""
        return f"R-{n:03d}"

    # -- derived data ------------------------------------------------------

    def summary(self) -> dict[str, int]:
        """Counts derived from the arrays. Never stored, always recomputed."""
        counts = {name: 0 for name in SEVERITIES}
        for finding in self.findings:
            counts[finding.severity] += 1
        return {
            "total_findings": len(self.findings),
            **counts,
            "total_recommendations": len(self.proactive_recommendations),
        }

    def sorted_findings(self) -> list[Finding]:
        """Most severe first, then by id. Stable across runs."""
        return sorted(self.findings, key=lambda f: (f.rank, f.id))

    def sorted_recommendations(self) -> list[Recommendation]:
        """Highest priority first, then by id."""
        return sorted(self.proactive_recommendations, key=lambda r: (r.rank, r.id))

    # -- validation --------------------------------------------------------

    def validate(self) -> "Report":
        """Validate the whole report. Returns ``self`` so it can be chained."""
        _require_text(self.site, "site")
        _require_pattern(self.audited_at, _TIMESTAMP_RE, "audited_at")
        try:
            datetime.strptime(self.audited_at, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError as exc:  # e.g. month 13, day 32
            raise SchemaError(f"audited_at: {self.audited_at!r} is not a real UTC timestamp") from exc

        seen_finding_ids: set[str] = set()
        for i, finding in enumerate(self.findings):
            if not isinstance(finding, Finding):
                raise SchemaError(f"findings[{i}]: expected a Finding, got {type(finding).__name__}")
            finding.validate(f"findings[{i}]")
            if finding.id in seen_finding_ids:
                raise SchemaError(f"findings[{i}].id: duplicate id {finding.id!r}")
            seen_finding_ids.add(finding.id)

        seen_rec_ids: set[str] = set()
        for i, rec in enumerate(self.proactive_recommendations):
            if not isinstance(rec, Recommendation):
                raise SchemaError(
                    f"proactive_recommendations[{i}]: expected a Recommendation, "
                    f"got {type(rec).__name__}"
                )
            rec.validate(f"proactive_recommendations[{i}]")
            if rec.id in seen_rec_ids:
                raise SchemaError(f"proactive_recommendations[{i}].id: duplicate id {rec.id!r}")
            seen_rec_ids.add(rec.id)

        if self.coverage is not None:
            if not isinstance(self.coverage, Coverage):
                raise SchemaError("coverage: expected a Coverage")
            self.coverage.validate()

        for i, skipped in enumerate(self.skipped_checks):
            if not isinstance(skipped, SkippedResult):
                raise SchemaError(
                    f"skipped_checks[{i}]: expected a SkippedResult, got {type(skipped).__name__}"
                )
            skipped.validate(f"skipped_checks[{i}]")

        # Belt and braces. summary() derives these, so a mismatch here means the
        # derivation itself broke rather than a caller miscounting.
        summary = self.summary()
        tier_total = sum(summary[name] for name in SEVERITIES)
        if tier_total != summary["total_findings"]:
            raise SchemaError(
                f"summary: severity counts sum to {tier_total} but total_findings "
                f"is {summary['total_findings']}"
            )
        return self

    # -- serialisation -----------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """Validate, then serialise deterministically."""
        self.validate()
        out: dict[str, Any] = {
            "site": self.site,
            "audited_at": self.audited_at,
            "summary": self.summary(),
            "findings": [f.to_dict() for f in self.sorted_findings()],
        }
        if self.proactive_recommendations:
            out["proactive_recommendations"] = [
                r.to_dict() for r in self.sorted_recommendations()
            ]
        if self.coverage is not None:
            out["coverage"] = self.coverage.to_dict()
        if self.skipped_checks:
            # Deterministic order, same rationale as Coverage.checks_skipped:
            # crawl order must not leak into the report and make two
            # identical audits diff.
            out["skipped_checks"] = [
                s.to_dict()
                for s in sorted(
                    self.skipped_checks,
                    key=lambda s: (s.source_skill, s.check, s.condition, s.scope),
                )
            ]
        return out

    def to_json(self, indent: int = 2) -> str:
        """Serialise to JSON. Key order is insertion order, not alphabetical."""
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Report":
        """Rebuild a report from parsed JSON.

        If the incoming document carries a ``summary``, it is checked against
        the freshly derived one. A mismatch is an error rather than something to
        silently correct - it means whatever produced the document was counting
        wrongly, and that is worth surfacing.
        """
        if not isinstance(raw, dict):
            raise SchemaError(f"report: expected an object, got {type(raw).__name__}")
        _reject_unknown(
            raw,
            ("site", "audited_at", "summary", "findings",
             "proactive_recommendations", "coverage", "skipped_checks"),
            "report",
        )

        report = cls(
            site=raw.get("site"),  # type: ignore[arg-type]
            audited_at=raw.get("audited_at"),  # type: ignore[arg-type]
            findings=[
                Finding.from_dict(f, f"findings[{i}]")
                for i, f in enumerate(raw.get("findings", []) or [])
            ],
            proactive_recommendations=[
                Recommendation.from_dict(r, f"proactive_recommendations[{i}]")
                for i, r in enumerate(raw.get("proactive_recommendations", []) or [])
            ],
            coverage=(
                Coverage.from_dict(raw["coverage"])
                if isinstance(raw.get("coverage"), dict)
                else None
            ),
            skipped_checks=[
                SkippedResult.from_dict(s, f"skipped_checks[{i}]")
                for i, s in enumerate(raw.get("skipped_checks", []) or [])
            ],
        )
        report.validate()

        incoming = raw.get("summary")
        if incoming is not None:
            derived = report.summary()
            if incoming != derived:
                raise SchemaError(
                    f"summary: document says {incoming!r} but the arrays derive {derived!r}"
                )
        return report

    @classmethod
    def from_json(cls, text: str) -> "Report":
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise SchemaError(f"report: not valid JSON ({exc})") from exc
        return cls.from_dict(raw)
