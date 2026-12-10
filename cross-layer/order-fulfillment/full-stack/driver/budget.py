"""Apply the same cumulative usage accounting to live turns and archived controller traces."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Budget:
    """A fixed policy shared by all arms of a rehearsal. Interrupt on the first crossing."""

    name: str
    limit: int

    def charge(self, usage):
        """Return counted tokens. Output already includes reasoning and input includes cache hits."""
        if self.name == GROWTH.name:
            raise ValueError("Growth requires ordered usage updates")
        return usage["totalTokens"] - (usage["cachedInputTokens"] if self.name == CALIBRATION.name else 0)

    def prompt(self, request):
        """Keep historical prompts intact and replace any old limit for the rehearsal."""
        if self.name == ORIGINAL.name:
            return request
        for label in ("model", "total model"):
            old = f"You have 45 minutes and 100,000 {label} tokens, whichever limit is reached first."
            request = request.replace(old, "")
        if "100,000" in request:
            raise ValueError("Check the legacy token limit in the task packet")
        if self.name == GROWTH.name:
            return (request.rstrip() + f"\n\nYou have 45 minutes or {self.limit:,} tokens, whichever limit "
                    "is reached first. Count all output and positive input growth beyond the previous "
                    "input plus output. The opening input is free. Cache hits do not affect this limit.\n")
        return (request.rstrip() + f"\n\nYou have 45 minutes or {self.limit:,} uncached input plus output "
                "tokens, whichever limit is reached first. Cached input does not count.\n")


ORIGINAL = Budget("total", 100_000)
CALIBRATION = Budget("uncached-plus-output", 60_000)
GROWTH = Budget("positive-growth-plus-output", 60_000)


class Meter:
    """Track a single fresh turn, rejecting incomplete or contradictory cumulative counters."""

    def __init__(self, policy):
        """Start without observations. A missing usage record is distinct from zero usage."""
        self.policy = policy
        self.usage = None
        self.updates = 0
        self.crossing = None
        self.context = None
        self.growth = 0

    def update(self, totals, last=None):
        """Consume a cumulative token notification and report whether the limit has been reached."""
        keys = ("inputTokens", "cachedInputTokens", "outputTokens", "totalTokens")
        if not isinstance(totals, dict) or any(
            type(totals.get(k)) is not int or totals[k] < 0 for k in keys
        ):
            raise ValueError("Missing or invalid usage counter")
        if (totals["cachedInputTokens"] > totals["inputTokens"]
                or totals["inputTokens"] + totals["outputTokens"] != totals["totalTokens"]):
            raise ValueError("Inconsistent usage counters")
        if self.usage and (any(totals[k] < self.usage[k] for k in keys)
                           or CALIBRATION.charge(totals) < CALIBRATION.charge(self.usage)):
            raise ValueError("Cumulative usage went backwards")
        if self.policy.name == GROWTH.name:
            # A skipped notification merges two requests and counts repeated context as new input.
            delta = {key: totals[key] - (self.usage[key] if self.usage else 0) for key in keys}
            if self.usage and delta["totalTokens"] == 0:
                # A repeated notification is not a new request with an empty context.
                return self.crossing is not None
            if not isinstance(last, dict) or any(
                type(last.get(k)) is not int or last[k] != v for k, v in delta.items()
            ):
                raise ValueError("Growth requires consecutive per-request usage")
            if self.context is not None:
                self.growth += max(0, delta["inputTokens"] - self.context)
            self.context = delta["totalTokens"]
        self.usage = totals.copy()
        self.updates += 1
        if self.crossing is None and self.charged >= self.policy.limit:
            self.crossing = self.updates
        return self.crossing is not None

    @property
    def charged(self):
        """Read the running charge without refunding a shrinking context or double counting output."""
        if self.usage is None:
            raise ValueError("No usage observations")
        if self.policy.name == GROWTH.name:
            return self.growth + self.usage["outputTokens"]
        return self.policy.charge(self.usage)

    def summary(self):
        """Report observed work and notification overrun without extrapolating a censored trace."""
        charged = self.charged
        return dict(charged=charged, overrun=max(0, charged - self.policy.limit),
                    updates=self.updates, firstCrossing=self.crossing)
