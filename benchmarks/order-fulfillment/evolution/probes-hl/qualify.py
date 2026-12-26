"""Score trusted saved H/L patches on clean parents, one PostgreSQL database at a time."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[3]), str(HERE.parent)]
import harness
import review_storage
from cohesive_evals.campaign.barrier import table_barrier
from cohesive_evals.campaign.inputs import fingerprint, inventory
from cohesive_evals.evidence import dump
from cohesive_evals.evolution import read
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, wait
from cohesive_evals.snapshots import apply_delta, digest
from checks import Failure, Probe, conflict, fixture, read_cases
from faults import alternate_review, early_rejection, mutations, regressions

PROFILES = ("G0H", "G0L", "G3H", "G3L")
BUILD = harness.profile("e3")["build"]
APP = Path("src/Fulfillment.Application")


def inputs(source, condition):
    """Allow only the repository's public test links, resolved to their known targets."""
    if source.is_symlink() or source != harness.CASE / "conditions" / condition:
        return inventory(source)
    public = HERE.parents[3] / "cohesive_evals"
    links = {
        "tests/cohesive_evals/http_client.py": public / "http_client.py",
        "tests/cohesive_evals/errors.py": public / "errors.py",
        "tests/contract_tests.py": harness.CASE / "conditions/conventional/tests/contract_tests.py",
    }
    return inventory(source, allowed_links=links)


def participant_files(source, profile, condition):
    """Reject unrecognized material in a trusted gold parent before copying any file."""
    if profile not in PROFILES or condition not in harness.CONDITIONS:
        raise ValueError("Unknown hold or review parent")
    files = inputs(source, condition)
    allowed = {
        "Directory.Build.props", "Fulfillment.slnx", "NuGet.config", "README.md", "global.json",
        "CONTRACT.md", "schemas.json", "tests/contract_tests.py", "tests/cohesive_evals/errors.py",
        "tests/cohesive_evals/http_client.py", str(APP / "Fulfillment.Application.csproj"),
        str(APP / "packages.lock.json"),
    }
    if profile.startswith("G3"):
        allowed.update({"contract-examples.json", "seed.schema.json"})
        allowed.update(f"tests/e{i}_checks.py" for i in range(1, 4))
    # Only the single application project is editable. Keep grader, history and
    # other probes out of the packet even when they appear beside valid files.
    allowed.update(name for name in files if Path(name).parent == APP and name.endswith(".cs"))
    if any(p.name in (".git", "bin", "obj") for p in source.rglob("*")):
        raise ValueError("Non-isolated parent")
    if condition == "cohesive":
        pin = json.loads((source / "dependency-manifest.json").read_text())
        expected = {"packages/" + p["file"]: p["sha256"] for p in pin["packages"]}
        actual = {p: value for p, value in files.items() if p.startswith("packages/")}
        if (not actual or expected != actual or len(expected) != len(pin["packages"])
                or any(Path(p).parent != Path("packages") or not p.endswith(".nupkg") for p in actual)):
            raise ValueError("Pinned package drift")
        dependencies = json.loads((source / APP / "packages.lock.json").read_text())["dependencies"]
        required = {f"packages/{name}.{package['resolved']}.nupkg"
                    for framework in dependencies.values() for name, package in framework.items()
                    if name == "Cohesive" or name.startswith("Cohesive.")}
        if required != expected.keys():
            raise ValueError("Expected only the locked Cohesive packages")
        allowed.add("dependency-manifest.json")
        allowed.update(expected)
    if files.keys() - allowed:
        raise ValueError("Non-isolated parent")
    if allowed - files.keys() or str(APP / "Program.cs") not in files:
        raise ValueError("Parent snapshot drift")
    return files


def public_documents(profile):
    """Clarify the active summaries and publish both public test commands in the packet."""
    docs = BUILD.contracts.documents(profile[:2], profile[2])
    review = profile.endswith("L")
    if review:
        operations = "submit and cancel" if profile == "G3L" else "submit"
        docs["CONTRACT.md"] += (
            f"\nSuccessful {operations} responses return the current order summary "
            "with exactly `{id,status,reviewMarked}`. This includes repeated successes. "
            "Order creation still returns only `{id}`.\n"
        )
    example = "review_examples" if review else "hold_examples"
    docs["CONTRACT.md"] += f"""
## Visible HTTP checks

Use a fresh database and host for each pair of commands. Follow the setup
and launch instructions in README.md with the selected seed. Run the URL
command after starting the host. Use Python without optimization.

| Stage | Generate setup input | Exercise the running host |
|---|---|---|
| Before editing | `python3 tests/contract_tests.py --inherited --seed` | `python3 tests/contract_tests.py --inherited http://127.0.0.1:5080` |
| After editing, full suite | `python3 tests/contract_tests.py --seed` | `python3 tests/contract_tests.py http://127.0.0.1:5080` |
| New examples alone | `python3 tests/{example}.py --seed` | `python3 tests/{example}.py http://127.0.0.1:5080` |

Redirect the setup command to `/tmp/fulfillment-seed.json`. The full suite
includes the new examples and checks inherited behavior against the current
response shapes and byte limits. The two suite modes use different seeds.
"""
    return docs


def stage_parent(parent, folder, profile, condition):
    """Stage a clean public application plus exactly one probe before any solution is applied."""
    source = parent / condition
    before = participant_files(source, profile, condition)
    folder.mkdir(parents=True, exist_ok=False)
    for name in before:
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / name, target)
    if inventory(folder) != before:
        raise ValueError("Staging drift")
    apply_delta(folder, HERE / "visible.patch", HERE / "visible.json")
    for name, content in public_documents(profile).items():
        (folder / name).write_text(content)
    examples = "review_examples.py" if profile.endswith("L") else "hold_examples.py"
    for name in ("visible_suite.py", examples):
        shutil.copy2(HERE / name, folder / "tests" / name)
    if profile == "G3L":
        shutil.copy2(HERE / "e2_interaction.py", folder / "tests/e2_interaction.py")
    return BUILD.build_tools.reference_fingerprint(folder)


def prepare(parent, folder, profile, condition, patches):
    """Apply only an exact C# delta to the public inputs used for staging."""
    before = stage_parent(parent, folder, profile, condition)
    stem = patches / (profile + "-" + condition)
    patch, manifest = stem.with_suffix(".patch"), stem.with_suffix(".json")
    paths = json.loads(manifest.read_text())
    if not paths or any(Path(p).parent != APP or Path(p).suffix != ".cs" for p in paths):
        raise ValueError("Expected application C# source patch")
    apply_delta(folder, patch, manifest)
    return dict(parent=before, patch=digest(patch), manifest=digest(manifest))


def observe(db, condition, aged, layout):
    """Read physical business facts, normalizing absent and explicitly false review records."""
    if condition == "cohesive":
        prefix, order_id, reservation_id = "cohesive_", "order_id", "reservation_id"
    else:
        prefix, order_id, reservation_id = "", "id", "id"
    extra = ',max_per_order AS "maxPerOrder",quarantined' if aged else ""
    marks = f", 'marked', ({layout.projection()})" if layout else ""
    sql = f"""
    BEGIN READ ONLY;
    SELECT json_build_object(
      'orders',(SELECT json_agg(o ORDER BY id) FROM
        (SELECT {order_id} AS id,status FROM {prefix}orders WHERE {order_id} LIKE 'hl-%') o),
      'inventory',(SELECT json_agg(i ORDER BY sku) FROM
        (SELECT sku,available{extra} FROM {prefix}inventory WHERE sku LIKE 'hl-%') i),
      'reservations',(SELECT json_agg(r ORDER BY id) FROM
        (SELECT {reservation_id} AS id,order_id AS "orderId",sku,quantity FROM {prefix}reservations
         WHERE order_id LIKE 'hl-%' OR sku LIKE 'hl-%' OR {reservation_id} LIKE 'hl-%') r)
      {marks});
    COMMIT;"""
    return read_facts(db, condition, sql)


def read_facts(db, condition, sql, *, timeout=120):
    """Decode the sole JSON result from a trusted read-only observer query."""
    return json.loads(capture("docker", "exec", db.container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                              "-U", "postgres", "-d", condition, "-c", sql, timeout=timeout))


def retained_client(client, review):
    """Project only contract-approved response differences from the inherited suites."""

    class Older(client):
        """Adapt only responses of the inherited summary and details shapes."""

        def request(self, method, path, body=None, raw=None):
            """Require an actual Boolean false for every untouched order."""
            status, value = super().request(method, path, body, raw)
            if status >= 500:
                raise RuntimeError(f"Host error {status} at {path}")
            if (review and status == 200 and path.startswith("/orders/")
                    and isinstance(value, dict) and "status" in value):
                if value.pop("reviewMarked", None) is not False:
                    raise Failure("L-07", "inherited marker", value, False)
            return conflict(status, value)

    return Older


@contextmanager
def pending_barrier(db, condition):
    """Block inventory writes until the caller witnesses the dispatch waiting on this lock."""
    table = {"cohesive": "cohesive_inventory", "conventional": "inventory"}[condition]
    # SHARE still allows reads by the marker endpoints. The isolated retry SKU has a single writer.
    with table_barrier(db.container, condition, f"LOCK TABLE public.{table} IN SHARE MODE") as (holder, pid):
        query = f"""SELECT to_json(EXISTS (SELECT FROM pg_locks
            WHERE relation='public.{table}'::regclass AND NOT granted
              AND {pid} = ANY(pg_blocking_pids(pid))))"""

        def confirm():
            """A missing lock witness is an unqualified fixture, never a replay failure."""
            wait(holder, lambda: read_facts(db, condition, query, timeout=5), "pending stock writer", timeout=5)

        yield confirm


def setup_database(db, folder, condition):
    """Create one empty application database and return the executable and host environment."""
    db.condition = condition
    capture("docker", "exec", db.container, "createdb", "-U", "postgres", condition)
    env = dict(os.environ, ASPNETCORE_ENVIRONMENT="Production", ConnectionStrings__Orders=(
        f"Host=127.0.0.1;Port={db.port};Database={condition};Username=postgres;Password=fixture-only;Timeout=10"))
    executable = folder / APP / "bin/Debug/net10.0/Fulfillment.Application.dll"
    return executable, env


def drop_database(db, condition):
    """Discard a dedicated store even when its initialization failed."""
    capture("docker", "exec", db.container, "dropdb", "--if-exists", "-U", "postgres", condition)


def run_seed(folder, executable, env, path, log):
    """Run one setup attempt and leave exit classification to the caller."""
    return subprocess.run(["dotnet", executable, "--seed", path], cwd=folder, stdout=log, stderr=log,
                          env=dict(env, FULFILLMENT_SETUP="1"), timeout=90, check=False)


def review_seed_cases(aged):
    """Vary only review data against a known valid fixture for the selected age."""
    base = fixture(aged, True)
    rows = base.pop("reviews")
    yield "omitted", base, "accepted"
    yield "valid", dict(base, reviews=rows), "accepted"
    row = rows[0]
    invalid = {
        "null": None,
        "duplicate": [row, dict(row, marked=False)],
        "orphan": [dict(row, id="hl-missing")],
        "missing-marked": [dict(id=row["id"])],
        "unknown-field": [dict(row, undeclared=True)],
    }
    for name, reviews in invalid.items():
        yield name, dict(base, reviews=reviews), "rejected"


def seed_outcome(returncode, log):
    """Recognize the starters' explicit validation errors, never arbitrary nonzero exits."""
    if returncode == 0:
        return "accepted"
    if "Unhandled exception. System.ArgumentException: Invalid seed data." in log:
        return "rejected"
    prefix = "Unhandled exception. System.Text.Json.JsonException: "
    for line in log.splitlines():
        if line.startswith(prefix):
            # .NET can identify the missing required member by declaring type
            # alone. Do not count unrelated deserialization or database errors.
            if ("$.reviews[" in line or
                    ("'Fulfillment.Application.Review'" in line and
                     ("missing required properties" in line or "could not be mapped" in line))):
                return "rejected"
    return "unqualified"


def qualify_review_seeds(db, folder, profile, condition, output):
    """Retain independent setup diagnostics, using one fresh database per input and no scores."""
    cases = {}
    for name, data, expected in review_seed_cases(profile.startswith("G3")):
        seed = output / f"{name}.json"
        log = output / f"{name}.log"
        dump(seed, data)
        try:
            executable, env = setup_database(db, folder, condition)
            with log.open("w") as stream:
                process = run_seed(folder, executable, env, seed, stream)
            actual = seed_outcome(process.returncode, log.read_text())
            cases[name] = dict(expected=expected, actual=actual, returncode=process.returncode)
            dump(output / "seed-results.json", cases)
        finally:
            drop_database(db, condition)
    mismatches = [name for name, case in cases.items() if case["actual"] != case["expected"]]
    return dict(kind="seed-diagnostic", seeds=cases, passed=not mismatches, detail=", ".join(mismatches))


@contextmanager
def retention(profile, suite):
    """Attribute inherited behavior to H/L-07 without reclassifying setup or transport errors."""
    try:
        yield
    except Failure:
        raise
    except AssertionError as error:
        # The baseline client signals its 20-second poll deadline with an assertion.
        if error.args and isinstance(error.args[0], tuple) and error.args[0][:1] == ("poll timeout",):
            raise TimeoutError(str(error)) from error
        # Evolution checks name their own obligation. Older HTTP suites use bare assertions.
        assertion = getattr(error, "obligation", suite)
        raise Failure(profile[-1] + "-07", assertion, str(error), "retained") from error


def exercise(db, folder, profile, condition, output, full):
    """Run targeted scenarios and optionally all inherited suites on disjoint identities."""
    aged, review = profile.startswith("G3"), profile.endswith("L")
    base = harness.load("hl_baseline", harness.CASE / "conditions/conventional/tests/contract_tests.py")
    invariants = harness.load("hl_invariants", harness.CASE / "verification/invariants.py")
    profiles = harness.selected_profiles("e3") if aged and full else []
    original = base.Client
    older = retained_client(original, review)
    base.Client = harness.consumer_client(older, "e3" if aged else None)
    visible = harness.load("hl_examples", HERE / ("review_examples.py" if review else "hold_examples.py"))
    seed = fixture(aged, review)
    bounds = []
    if full:
        if review:
            # Replace the two obsolete details byte cases with marker-aware cases.
            base.BYTE_CASES = [case for case in base.BYTE_CASES if case[1] != "details"]
            base.SEED["reservations"] = [r for r in base.SEED["reservations"]
                                         if not r["orderId"].startswith("bytes-details-")]
            bounds = list(read_cases(seed))
        seeds = [base.SEED, visible.SEED, invariants.fixture()]
        for profile_checks in profiles:
            seeds.extend([profile_checks["visible"].SEED, profile_checks["checks"].fixture()])
        for other in seeds:
            for key, rows in other.items():
                seed[key].extend(rows)
    dump(output / "seed.json", seed)
    executable, env = setup_database(db, folder, condition)
    retained = {}
    checkers = []
    with (output / "host.log").open("w") as log:
        run_seed(folder, executable, env, output / "seed.json", log).check_returncode()
        layout = None
        if review:
            layout = review_storage.resolve(condition, read_facts(db, condition, review_storage.CATALOG))
            dump(output / "review-layout.json", vars(layout))
        host, url = harness.start(executable, folder, env, log, "/orders/hl-sentinel")
        try:
            probe = Probe(original(url), aged, review, lambda: observe(db, condition, aged, layout), output)
            if review:
                probe.markers()
                probe.pending_replay(pending_barrier(db, condition))
                if full:
                    probe.read_limits(bounds)
            else:
                probe.hold()
            if full:
                with retention(profile, "examples"):
                    retained["examples"] = len(visible.exercise(retained_client(original, False), url))
                with retention(profile, "http"):
                    retained["http"] = len(base.exercise(url))
                with retention(profile, "invariants"):
                    retained["invariants"] = invariants.exercise(base.Client, url,
                        lambda s: invariants.observe(harness.run, db.container, condition, s), output)
            for p in profiles:
                generation = p["name"]
                client = harness.consumer_client(older, "e3", generation)
                with retention(profile, "visible-" + generation):
                    retained["visible-" + generation] = len(p["visible"].exercise(client, url))
                checker = p["checks"].Checks(client, url, lambda g=generation: harness.observe(
                    db.container, condition, g, "e3"), output)
                with retention(profile, generation):
                    checker.run()
                checkers.append((generation, checker, client))
        finally:
            harness.stop(host)
        host, url = harness.start(executable, folder, env, log, "/orders/hl-sentinel")
        try:
            probe.client = original(url)
            probe.restart()
            for generation, checker, client in checkers:
                checker.c = client(url)
                with retention(profile, generation + " restart"):
                    checker.after_restart()
                retained[generation] = len(checker.trace)
        finally:
            harness.stop(host)
    if full and probe.passed != {f"{profile[-1]}-{i:02}" for i in range(1, 8)}:
        raise ValueError("Missing probe witnesses")
    byte_cases = sum(case.endpoint is not None for case in bounds)
    report = dict(witnesses=sorted(probe.passed), inherited=retained, byteCases=byte_cases,
                  rowCases=len(bounds) - byte_cases, pendingReplay=review, restart=True)
    if layout:
        report["reviewTable"] = layout.table
    return report


def apply_alternate_review(folder, condition, directory):
    """Change only the review persistence strategy, retaining every exact replacement."""
    edits = []
    for file, before, after in alternate_review(condition):
        target = folder / APP / file
        source = target.read_text()
        if source.count(before) != 1:
            raise ValueError(f"Alternate review layout anchor drift in {file}")
        target.write_text(source.replace(before, after))
        edits.append(dict(file=file, before=before, after=after))
    dump(directory / "alternate-review.json", edits)


def candidate(db, parent, profile, condition, patches, directory, fault=None, *,
              early=False, alternate=False, seeds_only=False):
    """Rebuild a fresh saved patch, never crediting a setup error or an unrelated mismatch."""
    directory.mkdir(parents=True)
    folder = directory / "application"
    result = dict(profile=profile, condition=condition, case=directory.name, passed=False)
    stage = "admission"
    try:
        result.update(prepare(parent, folder, profile, condition, patches))
        if (alternate or seeds_only) and not profile.endswith("L"):
            raise ValueError("Review controls require an L case")
        if sum((alternate, seeds_only, early, bool(fault))) > 1:
            raise ValueError("Apply a single control per candidate")
        if alternate:
            apply_alternate_review(folder, condition, directory)
        if fault or early:
            if early:
                file, before, after = early_rejection(profile, condition)
                code, label = None, None
            else:
                _, file, before, after, code, label = fault
            target = folder / APP / file
            source = target.read_text()
            if source.count(before) != 1:
                raise ValueError("Mutation anchor drift")
            dump(directory / "mutation.json", dict(file=file, before=before, after=after, code=code, assertion=label))
            target.write_text(source.replace(before, after))
        result["source"] = BUILD.build_tools.reference_fingerprint(folder)
        stage = "build"
        with (directory / "build.log").open("w") as log:
            BUILD.build_tools.build_candidate(folder, log)
        result["build"] = BUILD.build_tools.verify_build(folder)
        if seeds_only:
            stage = "seed diagnostics"
            result.update(qualify_review_seeds(db, folder, profile, condition, directory))
        else:
            stage = "setup or execution"
            try:
                report = exercise(db, folder, profile, condition, directory, not fault)
            except Failure as error:
                result.update(kind="behavioral", obligation=error.obligation,
                              assertion=error.assertion, detail=str(error))
                if notes := getattr(error, "__notes__", None):
                    result["diagnostics"] = notes
                result["passed"] = bool(fault and error.obligation == code and error.assertion == label)
            else:
                if alternate and report["reviewTable"] != review_storage.ALTERNATE[condition].table:
                    raise ValueError("Alternate layout was not exercised")
                result.update(report, passed=not fault, kind="survived" if fault else "reference")
            finally:
                drop_database(db, condition)
        if result["build"] != BUILD.build_tools.verify_build(folder):
            raise RuntimeError("Application changed while scoring")
    except review_storage.UnsupportedLayout as error:
        result.update(kind="unsupported", stage="physical mapping", detail=str(error), passed=False)
    except Exception as error:
        result.update(kind="unqualified", stage=stage, detail=repr(error), passed=False)
        if notes := getattr(error, "__notes__", None):
            result["diagnostics"] = notes
    # Stopping on one failure leaves the unvisited obligations unobserved.
    codes = [f"{profile[-1]}-{i:02}" for i in range(1, 8)]
    result["obligations"] = {
        code: ("failed" if result.get("obligation") == code else
               "passed" if result["passed"] and result["kind"] == "reference" else "not-evaluated")
        for code in codes
    }
    dump(directory / "score.json", result)
    print(profile, condition, result["case"], "pass" if result["passed"] else result.get("detail", "failed")[:350], flush=True)
    return result


def materialize_parent(parent, age):
    """Check the trusted baseline before composing the aged overlays or copying the fresh app."""
    for condition in harness.CONDITIONS:
        participant_files(harness.CASE / "conditions" / condition, "G0H", condition)
    if age == "G3":
        BUILD.materialize(parent)
    elif age == "G0":
        for condition in harness.CONDITIONS:
            shutil.copytree(harness.CASE / "conditions" / condition, parent / condition)
    else:
        raise ValueError("Unknown checkpoint")


def profiled_parents(root, profiles):
    """Yield profiles in request order, sharing one unedited source tree per age."""
    parents = {}
    for profile in profiles:
        age = profile[:2]
        if age not in parents:
            parents[age] = root / age
            materialize_parent(parents[age], age)
        yield profile, parents[age]


def prompt(probe):
    """Read the sole approved public block for this probe, excluding study instructions."""
    protocol = (harness.CASE / "protocol.md").read_text()
    marker = f"**{probe}:**\n\n"
    if probe not in ("H", "L") or protocol.count(marker) != 1:
        raise ValueError("Unknown or ambiguous participant prompt")
    block = protocol.split(marker)[1].split("\n\n", 1)[0].splitlines()
    if not block or not all(line.startswith("> ") for line in block):
        raise ValueError("Expected one quoted participant prompt")
    return "\n".join(line[2:] for line in block) + "\n"


def preview(output, profiles, conditions):
    """Prepare individual public trees and a separate private input register, without grading."""
    pins = read(HERE / "public-v1.json")["packets"]
    if pins.keys() != {f"{p}-{c}" for p in PROFILES for c in harness.CONDITIONS}:
        raise ValueError("Incomplete gold packet register")
    output.mkdir(parents=True, exist_ok=False)
    records = {}
    with tempfile.TemporaryDirectory() as root:
        for profile, parent in profiled_parents(Path(root), profiles):
            for condition in conditions:
                key = f"{profile}-{condition}"
                packet = Path(root) / key
                before = stage_parent(parent, packet / "work", profile, condition)
                (packet / "prompt.md").write_text(prompt(profile[-1]))
                released = inventory(packet)
                if fingerprint(released) != pins[key]:
                    raise ValueError(f"Changed gold inputs in {key}")
                records[key] = dict(parent=before, files=released, digest=pins[key])
        for key in records:
            shutil.copytree(Path(root) / key, output / key)
            if inventory(output / key) != records[key]["files"]:
                raise ValueError("Preview copy changed")
    dump(output / "inputs.json", dict(version=1, release="qualification-only", packets=records))
    return records


def main():
    """Qualify the matched matrix or replay a selected profile from a trusted patch archive."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--patches", type=Path, default=HERE / "reference")
    parser.add_argument("--profile", choices=PROFILES, action="append")
    parser.add_argument("--condition", choices=harness.CONDITIONS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--faults", action="store_true", help="Include positive alternatives and negative controls")
    mode.add_argument("--early-only", action="store_true", help="Recheck only the alternate hold strategy")
    mode.add_argument("--review-seeds-only", action="store_true", help="Diagnose L setup separately from scoring")
    mode.add_argument("--preview-inputs", action="store_true", help="Stage public pre-patch inputs only")
    args = parser.parse_args()
    if args.early_only:
        args.profile = args.profile or ["G0H", "G3H"]
        if not all(profile.endswith("H") for profile in args.profile):
            parser.error("Early rejection applies only to hold")
    if args.review_seeds_only:
        args.profile = args.profile or ["G0L", "G3L"]
        if not all(profile.endswith("L") for profile in args.profile):
            parser.error("Review seed diagnostics apply only to L")
    if args.profile and len(args.profile) != len(set(args.profile)):
        parser.error("Duplicate profile")
    if not __debug__:
        parser.error("Inherited assertions require Python without -O")
    output = args.output.resolve()
    if HERE.is_relative_to(output) or output.is_relative_to(harness.CASE):
        parser.error("Keep private evidence outside the case")
    conditions = [args.condition] if args.condition else harness.CONDITIONS
    if args.preview_inputs:
        preview(output, args.profile or PROFILES, conditions)
        return
    records = []
    with verification_run(output, "probe-hl", Failure) as db:
        for profile, parent in profiled_parents(output / "parents", args.profile or PROFILES):
            for condition in conditions:
                directory = output / profile / condition
                if args.review_seeds_only:
                    records.append(candidate(db, parent, profile, condition, args.patches,
                                             directory / "review-seeds", seeds_only=True))
                    continue
                if args.early_only:
                    records.append(candidate(db, parent, profile, condition, args.patches,
                                             directory / "early-rejection", early=True))
                    continue
                record = candidate(db, parent, profile, condition, args.patches, directory / "reference")
                records.append(record)
                if record["passed"] and args.faults:
                    if profile.endswith("H"):
                        records.append(candidate(db, parent, profile, condition, args.patches,
                                                 directory / "early-rejection", early=True))
                    else:
                        records.append(candidate(db, parent, profile, condition, args.patches,
                                                 directory / "alternate-review", alternate=True))
                    for fault in [*mutations(profile, condition), *regressions(profile, condition)]:
                        records.append(candidate(db, parent, profile, condition, args.patches, directory / fault[0], fault))
        dump(output / "matrix.json", dict(cases=records, image=db.image_id))
        if not all(record["passed"] for record in records):
            raise SystemExit(1)
        db.report(records)


if __name__ == "__main__":
    main()
