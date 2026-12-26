"""Apply the same usage policies to live turns and archived controller traces."""

from collections.abc import Callable
from dataclasses import dataclass

from cohesive_evals.evidence import trace_events

USAGE_EVENT = "thread/tokenUsage/updated"
COUNTERS = ("inputTokens", "cachedInputTokens", "outputTokens", "totalTokens")


def token_update(event):
    """Return cumulative and optional last-request counts, ignoring unrelated controller events."""
    if event.get("method") != USAGE_EVENT:
        return None
    usage = event["params"]["tokenUsage"]
    return usage["total"], usage.get("last")


def token_updates(path):
    """Stream only usage notifications when the caller needs no intervening actions."""
    for event in trace_events(path):
        update = token_update(event)
        if update is not None:
            yield update


def gross(tokens, context=None):
    """Count all input and output, including cached input."""
    return tokens["totalTokens"]


def uncached(tokens, context=None):
    """Count uncached input and all output for either a delta or a cumulative total."""
    return tokens["totalTokens"] - tokens["cachedInputTokens"]


def growth(tokens, context):
    """Charge only output on the opening request, then add positive growth over the prior context."""
    added = 0 if context is None else max(0, tokens["inputTokens"] - context)
    return added + tokens["outputTokens"]


def output_only(tokens, context=None):
    """Count output once, including any reasoning already reported in it."""
    return tokens["outputTokens"]


@dataclass(frozen=True)
class Budget:
    """A per-request charging rule, its limit and the corresponding author instructions."""

    name: str
    limit: int
    step: Callable[[dict, int | None], int]
    instruction: str = ""
    requires_last: bool = False

    def prompt(self, request):
        """Keep historical packets intact and replace the legacy limit for rehearsals."""
        if not self.instruction:
            return request
        for label in ("model", "total model"):
            old = f"You have 45 minutes and 100,000 {label} tokens, whichever limit is reached first."
            request = request.replace(old, "")
        if "100,000" in request:
            raise ValueError("Check the legacy token limit in the task packet")
        return request.rstrip() + "\n\n" + self.instruction.format(limit=self.limit) + "\n"


ORIGINAL = Budget("total", 100_000, gross)
CALIBRATION = Budget("uncached-plus-output", 60_000, uncached,
                     "You have 45 minutes or {limit:,} uncached input plus output "
                     "tokens, whichever limit is reached first. Cached input does not count.")
GROWTH = Budget("positive-growth-plus-output", 60_000, growth,
                "You have 45 minutes or {limit:,} tokens, whichever limit is reached first. "
                "Count all output and positive input growth beyond the previous input plus output. "
                "The opening input is free. Cache hits do not affect this limit.", requires_last=True)
OUTPUT = Budget("output-only", 15_000, output_only,
                "You have 45 minutes or {limit:,} output tokens, whichever limit is reached first.")


class Meter:
    """Accumulate one turn's charges and preserve the first threshold crossing."""

    def __init__(self, policy, *, require_last=False):
        """Start a fresh turn. Detailed transcript analysis also needs per-request evidence."""
        self.policy = policy
        self.require_last = require_last or policy.requires_last
        self.usage = None
        self.delta = None
        self.updates = 0
        self.crossing = None
        self._charged = 0

    def update(self, totals, last=None):
        """Validate an update before charging it. Skipped requests would inflate context growth."""
        if not isinstance(totals, dict) or any(
            type(totals.get(k)) is not int or totals[k] < 0 for k in COUNTERS
        ):
            raise ValueError("Missing or invalid usage counter")
        if (totals["cachedInputTokens"] > totals["inputTokens"]
                or totals["inputTokens"] + totals["outputTokens"] != totals["totalTokens"]):
            raise ValueError("Inconsistent usage counters")
        delta = {k: totals[k] - (self.usage[k] if self.usage else 0) for k in COUNTERS}
        if min(delta.values()) < 0 or delta["cachedInputTokens"] > delta["inputTokens"]:
            raise ValueError("Cumulative usage went backwards or cache exceeds new input")
        if self.require_last:
            if delta["totalTokens"] == 0 and (self.usage is not None or last is None):
                # Duplicates retain the preceding context. Empty initialization
                # can omit the last request and has no charge.
                return self.crossing is not None
            if not isinstance(last, dict) or any(
                type(last.get(k)) is not int or last[k] != v for k, v in delta.items()
            ):
                raise ValueError("Expected consecutive per-request usage in tokenUsage.last")
            if delta["totalTokens"] == 0:
                # A verified zero last request is also initialization.
                return False
        context = self.delta["totalTokens"] if self.delta else None
        self._charged += self.policy.step(delta, context)
        self.delta = delta
        self.usage = totals.copy()
        self.updates += 1
        if self.crossing is None and self.charged >= self.policy.limit:
            self.crossing = self.updates
        return self.crossing is not None

    @property
    def charged(self):
        """Distinguish an observed zero charge from missing usage evidence."""
        if self.usage is None:
            raise ValueError("No usage observations")
        return self._charged

    def summary(self):
        """Report observed work and notification overrun without extrapolating a censored trace."""
        charged = self.charged
        return dict(charged=charged, overrun=max(0, charged - self.policy.limit),
                    updates=self.updates, firstCrossing=self.crossing)
