"""Tri-state outcome tracking for detection checks.

Every check function in every detector skill evaluates one or more
conditions (a template's canonical coverage, whether a page has an H1,
whether a chat widget's session persists...). Each evaluated condition must
resolve to exactly one of three states:

* ``FAIL``    - the condition was evaluated and a problem was confirmed.
  Always paired with the ``Finding`` the check already produces for it.
* ``PASS``    - the condition was evaluated and found clean.
* ``INSUFFICIENT_EVIDENCE`` - the condition could not be evaluated either
  way. Two different reasons collapse into this one state, and both are
  legitimate: the data needed was not available (a page failed to fetch,
  the crawl produced zero pages, a template's sample was too small to draw
  a template-wide conclusion from), or the condition does not apply to what
  was crawled at all (no chat widget was found anywhere, so "does its
  session persist" has no question to answer).

No check may silently return nothing for a condition it looked at but could
not resolve. Doing so is indistinguishable, downstream, from "checked and
clean" - which is exactly the false-negative shape this module exists to
close off. See ``skills/audit-orchestrator/references/severity-rubric.md``
for how ``INSUFFICIENT_EVIDENCE`` outcomes surface in the final report
(``Report.skipped_checks``, distinct from ``Coverage.checks_skipped`` - the
latter is for a whole check that never ran at all).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

__all__ = ["FAIL", "PASS", "INSUFFICIENT_EVIDENCE", "STATUSES", "CheckOutcome"]

FAIL = "FAIL"
PASS = "PASS"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"

STATUSES: tuple[str, ...] = (FAIL, PASS, INSUFFICIENT_EVIDENCE)


@dataclass(frozen=True)
class CheckOutcome:
    """One evaluated condition, in exactly one of the three states above.

    ``check`` is the function-level name, matching ``CHECKS_RUN`` /
    ``SKILL.md``'s numbering (e.g. ``"crawlability"``). ``condition`` is the
    specific thing evaluated within that check (e.g. ``"robots_block"``,
    ``"canonical_missing"``) - a stable identifier a caller can group or
    filter on, not free text restating the title. ``scope`` says what was
    evaluated: ``"site"``, ``"template:<name>"``, or ``"page:<url>"``.
    ``detail`` is always a human-readable, checkable reason - mirrors
    ``Finding.evidence`` for ``FAIL``, states the confirming observation for
    ``PASS``, and states why evaluation could not happen for
    ``INSUFFICIENT_EVIDENCE``. ``finding_id`` is required for ``FAIL`` (it
    always has a Finding behind it) and optional for
    ``INSUFFICIENT_EVIDENCE`` (an ``info``-severity disclosure Finding is
    sometimes emitted alongside a scope limit - e.g. deferring to an open
    render-gap finding - and this links the two); ``PASS`` must never carry
    one, since a clean result never produces a Finding.
    """

    check: str
    condition: str
    status: str
    detail: str
    scope: str = "site"
    finding_id: Optional[str] = None
    source_skill: str = ""

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(
                f"CheckOutcome.status: expected one of {STATUSES}, got {self.status!r}"
            )
        if self.status == FAIL and not self.finding_id:
            raise ValueError("CheckOutcome.status == FAIL requires a finding_id")
        if self.status == PASS and self.finding_id:
            raise ValueError("CheckOutcome.status == PASS must not carry a finding_id")
        if not self.detail or not self.detail.strip():
            raise ValueError("CheckOutcome.detail must be a non-empty, human-readable reason")
        if not self.check or not self.check.strip():
            raise ValueError("CheckOutcome.check must be non-empty")
        if not self.condition or not self.condition.strip():
            raise ValueError("CheckOutcome.condition must be non-empty")

    @property
    def is_insufficient(self) -> bool:
        return self.status == INSUFFICIENT_EVIDENCE

    @property
    def is_fail(self) -> bool:
        return self.status == FAIL

    @property
    def is_pass(self) -> bool:
        return self.status == PASS
