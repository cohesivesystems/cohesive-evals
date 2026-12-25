"""Check that an early alternate lookup fails even when the committed ledgers look correct."""

import argparse
from pathlib import Path
import shutil
import tempfile

from predecessor import verify
from verify_fallback import HERE, grade, p1, p3


def challenge(original, handoff, candidate, output):
    """Plant one premature lookup in a disposable copy without changing the graded application."""
    parent = verify("conventional", original, handoff)
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory) / "early"
        shutil.copytree(candidate, work)
        p1.replace(work / p1.PROJECT / "PartnerReservations.cs",
                   "            using var client = clients.CreateClient(pending.Provider);", """
            if (pending.Provider == "South" && pending.Original is null)
            {
                using var early = clients.CreateClient("North");
                using var ignored = await early.GetAsync(
                    $"reservations/by-key/{Uri.EscapeDataString(pending.Key)}", cancellationToken);
            }
            using var client = clients.CreateClient(pending.Provider);""")
        result = grade("conventional", work, handoff, parent["handoff"])
        print(result)
        label = result.get("assertion", "").partition("/")[0]
        if result["kind"] != "behavioral" or label != "proof-before-crossing":
            raise RuntimeError(result)
        # Drop the generated order ID. The assertion class and observed ordering are stable.
        result["assertion"] = label
        names = ["challenge_fallback.py", "verify_fallback.py", "fallback_provider.py", "conventional.patch"]
        p1.dump(output, dict(parent=p3.digest(candidate), application=p3.digest(work), early=result,
                             inputs={name: p1.sha(HERE / name) for name in names}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("original", "handoff", "candidate", "output"):
        parser.add_argument(argument, type=Path)
    options = parser.parse_args()
    challenge(options.original.resolve(), options.handoff.resolve(), options.candidate.resolve(),
              options.output.resolve())
