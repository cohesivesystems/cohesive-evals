"""Replay Temporal .NET suites with just the application's crash selector disconnected."""
import argparse
from pathlib import Path
from statistics import mean
import subprocess
import tempfile

from cohesive_evals.evidence import dump, read_json, sha
from matched_durability import TEMPORAL_NET, run_recovery_tests
from matched_report import DURABLE, EXTENDED, PROVIDERS, SIX_STACKS, repeated_contention
from native_history import candidate_host, restore


def disconnect(work):
    """Redirect every crash selector lookup in production source, rejecting an absent control."""
    changed = {}
    selector = 'Environment.GetEnvironmentVariable("EVAL_CRASH_POINT")'
    for path in sorted((work / "src").rglob("*.cs")):
        source = path.read_text()
        count = source.count(selector)
        if not count:
            continue
        before = sha(path)
        path.write_text(source.replace(selector, selector.replace("EVAL_", "DISABLED_")))
        changed[str(path.relative_to(work))] = dict(before=before, after=sha(path), count=count)
    if not changed:
        raise ValueError("No application crash selector found")
    return changed


def probe(folder):
    """Build a temporary verified submission and report the suite separately from build errors."""
    dispatch = read_json(folder / "dispatch.json")
    patch = folder / "submission.patch"
    with tempfile.TemporaryDirectory() as tmp:
        work, archive, digest = restore(Path(tmp), TEMPORAL_NET, dispatch, patch)
        changes = disconnect(work)
        with candidate_host(work, dispatch) as (host, build):
            if build.returncode:
                result = dict(kind="build", phase="application", exitCode=build.returncode)
            else:
                result = run_recovery_tests(host, work, archive.parent, digest, arm=TEMPORAL_NET)
        return dict(dispatchSha256=sha(folder / "dispatch.json"), patchSha256=sha(patch),
                    changes=changes, result=result)


def measurements(row):
    """Collect per-turn charges, observed shell bytes and added C# lines from a verified submission."""
    folder = DURABLE / row["session"]
    usage = read_json(folder / "session.json")["usage"]
    budget = row["budget"]
    activity = row["activity"]
    data = dict(opening=budget["openingInput"], later=budget["laterInput"], output=budget["output"],
                charged=row["charged"], commands=budget["commands"],
                missing=sum(group["missing"] for group in activity.values()),
                visible=sum(group["outputBytes"] for group in activity.values()),
                production=0, tests=0)
    for column, labels in (("lookup", ("inspect", "sdk", "example")), ("execute", ("build", "run"))):
        data[column] = sum(group["outputBytes"] for label, group in activity.items() if label in labels)
    if "reasoningOutputTokens" in usage:
        data["reasoning"] = usage["reasoningOutputTokens"]
    # Numstat reads the frozen patch without applying it or counting unchanged starter code.
    with tempfile.TemporaryDirectory() as tmp:
        stats = subprocess.check_output(["git", "apply", "--numstat", str(folder / "submission.patch")],
                                        cwd=tmp, text=True)
    for line in stats.splitlines():
        added, _, name = line.split("\t", 2)
        if name.endswith(".cs") and name.startswith(("src/", "tests/")):
            data["production" if name.startswith("src/") else "tests"] += int(added)
    return data


def report():
    """Render model-specific C# means and linked observations from the verified comparison."""
    columns = ("opening", "later", "output", "reasoning", "charged", "commands", "lookup", "execute",
               "visible", "missing", "production", "tests")
    header = "| Stack | Author | " + " | ".join(columns) + " |"
    rule = "| --- | --- |" + " ---: |" * len(columns)
    summary = ["# C# author measurements", "", "See the [definitions and interpretation](README.md). "
               "Means use three turns each and round independently. A dash means unreported.",
               "", "## Means", "", header, rule]
    details = ["", "## Individual submissions", "", header, rule]
    rows = repeated_contention(extended=True)
    for arm in ("cohesive", TEMPORAL_NET, "conventional"):
        for provider, author in PROVIDERS.items():
            group = [r for r in rows if r["arm"] == arm and r["provider"] == provider]
            values = []
            for row in group:
                data = measurements(row)
                values.append(data)
                link = f'[{author} {row["turn"]}](../../{row["session"]}/submission.patch)'
                cells = [f"{data[key]:,}" if key in data else "—" for key in columns]
                details.append(f'| {SIX_STACKS[arm]} | {link} | ' + " | ".join(cells) + " |")
            cells = [f"{mean(v[key] for v in values):,.0f}" if all(key in v for v in values) else "—"
                     for key in columns]
            summary.append(f"| {SIX_STACKS[arm]} | {author} | " + " | ".join(cells) + " |")
    return "\n".join(summary + details) + "\n"


def main():
    """Write one diagnostic to a new file. Surface setup errors without recording a suite failure."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("turn", choices=[f"{p}{n}" for p in PROVIDERS for n in (1, 2, 3)])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output path")
    record = probe(EXTENDED / TEMPORAL_NET / args.turn)
    dump(args.output, record)
    print(args.turn, record["result"]["kind"])


if __name__ == "__main__":
    main()
