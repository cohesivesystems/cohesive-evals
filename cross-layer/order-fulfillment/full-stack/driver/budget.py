"""Apply the same cumulative usage accounting to live turns and archived controller traces."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Budget:
    """A fixed policy shared by all arms of a rehearsal. Interrupt on the first crossing."""

    name: str
    limit: int

    def charge(self, usage):
        """Return counted tokens. Output already includes reasoning and input includes cache hits."""
        return usage["totalTokens"] - (usage["cachedInputTokens"] if self == CALIBRATION else 0)

    def prompt(self, request):
        """Keep historical prompts intact and replace any old limit for the rehearsal."""
        if self == ORIGINAL:
            return request
        for label in ("model", "total model"):
            old = f"You have 45 minutes and 100,000 {label} tokens, whichever limit is reached first."
            request = request.replace(old, "")
        if "100,000" in request:
            raise ValueError("Check the legacy token limit in the task packet")
        return (request.rstrip() + f"\n\nYou have 45 minutes or {self.limit:,} uncached input plus output "
                "tokens, whichever limit is reached first. Cached input does not count.\n")


ORIGINAL = Budget("total", 100_000)
CALIBRATION = Budget("uncached-plus-output", 60_000)


class Meter:
    """Track a single fresh turn, rejecting incomplete or contradictory cumulative counters."""

    def __init__(self, policy):
        """Start without observations. A missing usage record is distinct from zero usage."""
        self.policy = policy
        self.usage = None
        self.updates = 0
        self.crossing = None

    def update(self, totals):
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
        self.usage = totals.copy()
        self.updates += 1
        if self.crossing is None and self.policy.charge(totals) >= self.policy.limit:
            self.crossing = self.updates
        return self.crossing is not None

    def summary(self):
        """Report observed work and notification overrun without extrapolating a censored trace."""
        if self.usage is None:
            raise ValueError("No usage observations")
        charged = self.policy.charge(self.usage)
        return dict(charged=charged, overrun=max(0, charged - self.policy.limit),
                    updates=self.updates, firstCrossing=self.crossing)
