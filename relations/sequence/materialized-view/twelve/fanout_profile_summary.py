"""Report CPU, wall time and approximate managed allocation per 4,451-root rename."""
from statistics import mean

from skew_summary import ARMS, HERE, quiet, read_json

BINDING = ("roots", "requests", "admit", "attach", "validate")
INPUTS = ("source", *BINDING)
GROUPS = {"inputs": INPUTS, "binding": BINDING, "throughProjection": (*INPUTS, "projection")}


def costs(samples, phases):
    """Compute per-operation totals for disjoint phases, treating absent phases as zero."""
    def average(key):
        """Sum across pages before averaging across measured operations."""
        return mean(sum(s["phases"][p][key] for p in phases if p in s["phases"]) for s in samples)

    return average("cpuMs"), average("ms"), average("bytes") / 2**20


def report(rows):
    """Show component and grouped means for the same paired operations in both arms."""
    for size in (400, 800):
        for arm in ARMS:
            samples = [r["results"][arm]["samples"][-1] for r in rows]
            selected = [s for s in samples if s["page"] == size]
            if not selected:
                continue
            phases = tuple(selected[0]["phases"])
            print(size, arm, len(selected), "CPU ms / wall ms / MiB")
            groups = {p: (p,) for p in phases} | GROUPS | {"total": phases}
            for name, members in groups.items():
                print(name, *(round(x, 3) for x in costs(selected, members)))


if __name__ == "__main__":
    cycles = [r for r in read_json(HERE / "fanout-profile.json")["conditions"]["runs"] if r["step"] >= 5]
    print("All")
    report(cycles)
    print("Low load")
    report([r for r in cycles if quiet(r)])
