"""Scan budget: the single place the < 5 minute runtime guarantee is enforced.

The contest caps a typical audit at five minutes. That cap is not a per-request
timeout - it is a whole-audit deadline shared by three detector skills that run
as **separate processes**. An in-process counter cannot express that, so the
budget travels as an **absolute wall-clock deadline** (``deadline_epoch``) which
the orchestrator computes once and passes to each lane on the command line.
Every lane then measures itself against the same instant.

Two clocks, deliberately:

* ``time.time()`` for the shared deadline, because only a wall-clock instant is
  meaningful across process boundaries.
* ``time.monotonic()`` for elapsed-time accounting inside one process, because
  it cannot jump backwards if the system clock is adjusted mid-audit.

The budget is also where politeness lives. Rate limiting is not a courtesy
bolted onto the fetcher; it is a cost that has to be paid out of the same time
allowance as everything else, so it belongs in the same object.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Optional

__all__ = ["Budget", "BudgetExhausted"]

#: Whole-audit ceiling from the contest brief.
HARD_RUNTIME_CAP_SECONDS = 300.0

#: Default slice of that cap available for network work. The remainder is
#: headroom for the invoking agent's own reasoning, aggregation and report
#: writing, none of which is free.
DEFAULT_TOTAL_SECONDS = 210.0


class BudgetExhausted(RuntimeError):
    """Raised only where a caller has opted into exceptions.

    The default style in this codebase is to *ask* (``budget.exhausted``,
    ``budget.can_afford``) rather than to catch. A check that stops early
    because the budget ran out is a normal outcome to be recorded in
    ``coverage``, not an error condition.
    """


@dataclass
class Budget:
    """A shared, depletable allowance for one audit run."""

    # -- caps ---------------------------------------------------------------
    max_pages: int = 40
    max_depth: int = 3
    request_timeout: float = 10.0
    total_seconds: float = DEFAULT_TOTAL_SECONDS
    per_origin_delay: float = 0.4
    max_response_bytes: int = 2_000_000
    max_redirects: int = 5

    #: Absolute wall-clock instant the whole audit must finish by. When set,
    #: this wins over ``total_seconds`` - it is how three separate lane
    #: processes stay inside one shared allowance.
    deadline_epoch: Optional[float] = None

    # -- consumption --------------------------------------------------------
    pages_fetched: int = 0
    requests_made: int = 0
    bytes_downloaded: int = 0
    robots_disallowed: int = 0
    errors: int = 0
    delay_seconds_paid: float = 0.0

    _started_monotonic: Optional[float] = field(default=None, repr=False)
    _started_epoch: Optional[float] = field(default=None, repr=False)

    # -- lifecycle ----------------------------------------------------------

    def start(self) -> "Budget":
        """Begin the clock. Idempotent, so a lane can call it defensively."""
        if self._started_monotonic is None:
            self._started_monotonic = time.monotonic()
            self._started_epoch = time.time()
            if self.deadline_epoch is None:
                self.deadline_epoch = self._started_epoch + self.total_seconds
        return self

    @classmethod
    def for_lane(cls, deadline_epoch: float, **overrides: Any) -> "Budget":
        """Construct a lane-local budget bound to the orchestrator's deadline."""
        return cls(deadline_epoch=deadline_epoch, **overrides).start()

    # -- time ---------------------------------------------------------------

    @property
    def elapsed(self) -> float:
        if self._started_monotonic is None:
            return 0.0
        return time.monotonic() - self._started_monotonic

    @property
    def remaining(self) -> float:
        """Seconds left before the shared deadline. Never negative."""
        if self.deadline_epoch is None:
            return max(0.0, self.total_seconds - self.elapsed)
        return max(0.0, self.deadline_epoch - time.time())

    @property
    def out_of_time(self) -> bool:
        return self.remaining <= 0.0

    @property
    def out_of_pages(self) -> bool:
        return self.pages_fetched >= self.max_pages

    @property
    def exhausted(self) -> bool:
        return self.out_of_time or self.out_of_pages

    def can_afford(self, seconds: float, *, pages: int = 0) -> bool:
        """Whether an operation of roughly this cost still fits.

        Used for **pre-dispatch gating**: the orchestrator asks before starting
        an expensive lane, so a check is either run properly or skipped and
        recorded - never started and abandoned halfway, which would leave the
        report claiming coverage it does not have.
        """
        if pages and self.pages_fetched + pages > self.max_pages:
            return False
        return self.remaining > seconds

    def reason_exhausted(self) -> Optional[str]:
        """Human-readable cause, ready to drop into ``coverage.checks_skipped``."""
        if self.out_of_time:
            return "scan budget exhausted: whole-audit deadline reached"
        if self.out_of_pages:
            return f"scan budget exhausted: page cap of {self.max_pages} reached"
        return None

    # -- consumption accounting --------------------------------------------

    def note_request(self, *, nbytes: int = 0, is_page: bool = True) -> None:
        self.requests_made += 1
        self.bytes_downloaded += nbytes
        if is_page:
            self.pages_fetched += 1

    def note_disallowed(self) -> None:
        self.robots_disallowed += 1

    def note_error(self) -> None:
        self.errors += 1

    def note_delay(self, seconds: float) -> None:
        self.delay_seconds_paid += seconds

    def require(self) -> None:
        """Raise if the budget is spent. For the rare caller that wants control flow."""
        reason = self.reason_exhausted()
        if reason:
            raise BudgetExhausted(reason)

    # -- reporting ----------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        """Fields for the report's ``coverage`` block and for debugging."""
        return {
            "pages_fetched": self.pages_fetched,
            "requests_made": self.requests_made,
            "robots_disallowed_paths": self.robots_disallowed,
            "bytes_downloaded": self.bytes_downloaded,
            "errors": self.errors,
            "elapsed_seconds": round(self.elapsed, 2),
            "remaining_seconds": round(self.remaining, 2),
            "delay_seconds_paid": round(self.delay_seconds_paid, 2),
        }

    def describe_caps(self) -> dict[str, Any]:
        """The caps themselves, so a report can state what it was allowed to do."""
        return {
            "max_pages": self.max_pages,
            "max_depth": self.max_depth,
            "request_timeout": self.request_timeout,
            "per_origin_delay": self.per_origin_delay,
            "total_seconds": self.total_seconds,
        }
