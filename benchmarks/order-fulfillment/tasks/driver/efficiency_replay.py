"""Run supplemental diagnostics on frozen submissions without altering matched scores."""
import argparse
from pathlib import Path
import tempfile

from matched_durability import EFFICIENCY, SDK, dotnet_grade, read_json, record, sha
from native_history import restore

POINT = "after-admission-commit"


def replay(folder, target, *, current_host=False, timing=False):
    """Replay a frozen failure, optionally qualifying the new host or varying crash timing."""
    original = read_json(folder / "grade.json")
    typed = (original["kind"] == "startup" and
             "observer requires a process host factory" in original.get("detail", ""))
    if not typed and not any(c["point"] == POINT and c["kind"] == "behavior"
                             for c in original.get("cases", [])):
        raise ValueError("No matching failure to investigate")
    if timing and typed:
        raise ValueError("Timing requires a committed admission failure")
    patch = folder / "submission.patch"
    dispatch = read_json(folder / "dispatch.json")
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        work, _, _ = restore(root, "cohesive", dispatch, patch)
        for _ in range(1 if typed or current_host or timing else 2):
            result = dotnet_grade(work, SDK, tests=False, arm="cohesive", stage=root / "stage",
                                  observer=True, core_replay=True, policies=True, concurrency=True,
                                  replay_point=None if typed or current_host else POINT,
                                  type_replay=typed and not current_host, current_host=current_host,
                                  replay_delays=(50, 100, 150, 200, 250, 300) * 3 if timing else None)
            results.append(result)
    evidence = dict(session=str(folder.relative_to(EFFICIENCY)), dispatchSha256=sha(folder / "dispatch.json"),
                    patchSha256=sha(patch))
    if current_host:
        evidence["result"] = results[0]
    else:
        evidence.update(point=None if typed else POINT, replays=results)
    record(target, evidence)


def main():
    """Select an archived trial and require a fresh destination for its unscored replay."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", choices=[str(p.parent.relative_to(EFFICIENCY))
                                            for p in EFFICIENCY.glob("*/*/grade.json")])
    parser.add_argument("target", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--current-host", action="store_true", help="Run the complete new observer schedule")
    mode.add_argument("--timing", action="store_true", help="Vary the old observer marker-to-kill delay")
    args = parser.parse_args()
    if args.target.exists():
        parser.error("Use a new output file")
    replay(EFFICIENCY / args.session, args.target, current_host=args.current_host, timing=args.timing)


if __name__ == "__main__":
    main()
