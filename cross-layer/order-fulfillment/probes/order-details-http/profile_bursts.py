"""Collect or verify the Order Details bursts comparisons."""

from pathlib import Path

from cohesive_evals.order_details.bursts import LABELS
from cohesive_evals.order_details.profiles import main

APP = Path(__file__).resolve().parent


def build_probes(root, sdk):
    """Prepare the instrumented hosts with the original bounded control."""
    from prepare import build_profile

    root.mkdir()
    return build_profile(
        root,
        sdk,
        APP / "tail",
        "parallel",
        APP / "io/serial",
        LABELS,
        pool_patch=APP / "burst/pulse.patch",
    )


if __name__ == "__main__":
    main(APP, APP.parents[3], build_probes=build_probes)
