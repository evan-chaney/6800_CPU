"""Exceptions raised by the core."""


class SimError(Exception):
    """Base class for simulator errors."""


class BusError(SimError):
    """A bus rule was broken in strict mode: contention, a floating bus that something
    latches, or a combinational loop. `issue` is the BusIssue that triggered it."""

    def __init__(self, issue, record=None):
        super().__init__(str(issue))
        self.issue = issue
        self.record = record     # the StepRecord of the failing step, when available


class HaltedError(SimError):
    """The CPU is halted (WAI with no interrupt pending) and nothing can wake it."""
