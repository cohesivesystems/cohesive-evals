"""Score trusted saved H/L patches on clean parents, one PostgreSQL database at a time."""
import argparse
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
from cohesive_evals.campaign.chain import fingerprint, inventory
from cohesive_evals.evolution import read
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture
from cohesive_evals.snapshots import apply_delta, digest
from checks import Failure, Probe, byte_cases, fixture
from faults import early_rejection, mutations, regressions

PROFILES = ("G0H", "G0L", "G3H", "G3L")
BUILD = harness.profile("e3")["build"]
APP = Path("src/Fulfillment.Application")


def write(path, data):
    """Retain structured evidence outside the source and sealed application trees."""
    path.write_text(json.dumps(data, indent=2) + "\n")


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
    files = {}
    for item in source.rglob("*"):
        name = item.relative_to(source).as_posix()
        if item.is_symlink() and item.resolve() != links.get(name):
            raise ValueError("Unexpected link in gold application")
        if item.is_dir():
            continue
        if not item.is_file() or item.stat().st_nlink != 1:
            raise ValueError("Unexpected linked or special input")
        files[name] = digest(item)
    return files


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


def observe(db, condition, aged, review):
    """Read physical business facts, normalizing absent and explicitly false review records."""
    if condition == "cohesive":
        prefix, order_id, reservation_id = "cohesive_", "order_id", "reservation_id"
    else:
        prefix, order_id, reservation_id = "", "id", "id"
    extra = ',max_per_order AS "maxPerOrder",quarantined' if aged else ""
    marks = ""
    if review:
        marks = f""", 'marked', (SELECT coalesce(json_agg(order_id ORDER BY order_id),'[]')
                     FROM {prefix}reviews WHERE order_id LIKE 'hl-%' AND marked)"""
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
    return json.loads(capture("docker", "exec", db.container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                              "-U", "postgres", "-d", condition, "-c", sql))


def retained_client(client, review):
    """Check the new default on older orders before projecting away the marker."""
    if not review:
        return client

    class Older(client):
        """Adapt only responses of the inherited summary and details shapes."""

        def request(self, method, path, body=None, raw=None):
            """Require an actual Boolean false for every untouched order."""
            status, value = super().request(method, path, body, raw)
            if status == 200 and path.startswith("/orders/") and isinstance(value, dict) and "status" in value:
                if value.pop("reviewMarked", None) is not False:
                    raise Failure("L-07", "inherited marker", value, False)
            return status, value

    return Older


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
            bounds = list(byte_cases(seed))
        seeds = [base.SEED, visible.SEED, invariants.fixture()]
        for profile_checks in profiles:
            seeds.extend([profile_checks["visible"].SEED, profile_checks["checks"].fixture()])
        for other in seeds:
            for key, rows in other.items():
                seed[key].extend(rows)
    write(output / "seed.json", seed)
    db.condition = condition
    capture("docker", "exec", db.container, "createdb", "-U", "postgres", condition)
    env = dict(os.environ, ASPNETCORE_ENVIRONMENT="Production", ConnectionStrings__Orders=(
        f"Host=127.0.0.1;Port={db.port};Database={condition};Username=postgres;Password=fixture-only;Timeout=10"))
    executable = folder / APP / "bin/Debug/net10.0/Fulfillment.Application.dll"
    retained = {}
    checkers = []
    with (output / "host.log").open("w") as log:
        subprocess.run(["dotnet", executable, "--seed", output / "seed.json"], cwd=folder, stdout=log, stderr=log,
                       env=dict(env, FULFILLMENT_SETUP="1"), check=True, timeout=90)
        host, url = harness.start(executable, folder, env, log, "/orders/hl-sentinel")
        try:
            probe = Probe(original(url), aged, review, lambda: observe(db, condition, aged, review), output)
            if review:
                probe.markers()
            else:
                probe.hold()
            for order, marked, size in bounds:
                status, payload = probe.client.request_bytes("GET", f"/orders/{order}/details")
                if status >= 500:
                    raise RuntimeError("Details host error")
                if size <= 1_000_000:
                    probe.check("L-02", "inclusive byte limit", (status, len(payload)), (200, size))
                    probe.check("L-02", "boundary marker", json.loads(payload)["reviewMarked"], marked)
                else:
                    probe.check("L-02", "over byte limit", (status, json.loads(payload)),
                                (422, dict(code="ReadResultTooLarge")))
            if full:
                retained["examples"] = len(visible.exercise(original, url))
                retained["http"] = len(base.exercise(url))
                retained["invariants"] = invariants.exercise(base.Client, url,
                    lambda s: invariants.observe(harness.run, db.container, condition, s), output)
            for p in profiles:
                generation = p["name"]
                client = harness.consumer_client(older, "e3", generation)
                retained["visible-" + generation] = len(p["visible"].exercise(client, url))
                checker = p["checks"].Checks(client, url, lambda g=generation: harness.observe(
                    db.container, condition, g, "e3"), output)
                try:
                    checker.run()
                except p["checks"].BehavioralFailure as error:
                    raise Failure(profile[-1] + "-07", error.obligation, str(error), "retained") from error
                checkers.append((generation, checker, client))
        finally:
            harness.stop(host)
        host, url = harness.start(executable, folder, env, log, "/orders/hl-sentinel")
        try:
            probe.client = original(url)
            probe.restart()
            for generation, checker, client in checkers:
                checker.c = client(url)
                checker.after_restart()
                retained[generation] = len(checker.trace)
        finally:
            harness.stop(host)
    if full and probe.passed != {f"{profile[-1]}-{i:02}" for i in range(1, 8)}:
        raise ValueError("Missing probe witnesses")
    return dict(witnesses=sorted(probe.passed), inherited=retained, byteCases=len(bounds), restart=True)


def candidate(db, parent, profile, condition, patches, directory, fault=None, *, early=False):
    """Rebuild a fresh saved patch, never crediting a setup error or an unrelated mismatch."""
    directory.mkdir(parents=True)
    folder = directory / "application"
    result = dict(profile=profile, condition=condition, case=directory.name, passed=False)
    stage = "admission"
    try:
        result.update(prepare(parent, folder, profile, condition, patches))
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
            write(directory / "mutation.json", dict(file=file, before=before, after=after, code=code, assertion=label))
            target.write_text(source.replace(before, after))
        result["source"] = BUILD.build_tools.reference_fingerprint(folder)
        stage = "build"
        with (directory / "build.log").open("w") as log:
            BUILD.build_tools.build_candidate(folder, log)
        result["build"] = BUILD.build_tools.verify_build(folder)
        stage = "setup or execution"
        try:
            report = exercise(db, folder, profile, condition, directory, not fault)
        except Failure as error:
            result.update(kind="behavioral", obligation=error.obligation, assertion=error.assertion, detail=str(error))
            result["passed"] = bool(fault and error.obligation == code and error.assertion == label)
        else:
            result.update(report, passed=not fault, kind="survived" if fault else "reference")
        finally:
            capture("docker", "exec", db.container, "dropdb", "--if-exists", "-U", "postgres", condition)
        if result["build"] != BUILD.build_tools.verify_build(folder):
            raise RuntimeError("Application changed while scoring")
    except Exception as error:
        result.update(kind="unqualified", stage=stage, detail=repr(error), passed=False)
    # Stopping on one failure leaves the unvisited obligations unobserved.
    codes = [f"{profile[-1]}-{i:02}" for i in range(1, 8)]
    result["obligations"] = {
        code: ("failed" if result.get("obligation") == code else
               "passed" if result["passed"] and result["kind"] == "reference" else "not-evaluated")
        for code in codes
    }
    write(directory / "score.json", result)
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
        for profile in profiles:
            parent = Path(root) / profile[:2]
            if not parent.exists():
                materialize_parent(parent, profile[:2])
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
    write(output / "inputs.json", dict(version=1, release="qualification-only", packets=records))
    return records


def main():
    """Qualify the matched matrix or replay a selected profile from a trusted patch archive."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--patches", type=Path, default=HERE / "reference")
    parser.add_argument("--profile", choices=PROFILES, action="append")
    parser.add_argument("--condition", choices=harness.CONDITIONS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--faults", action="store_true", help="Include early rejection and negative controls")
    mode.add_argument("--early-only", action="store_true", help="Recheck only the alternate hold strategy")
    mode.add_argument("--preview-inputs", action="store_true", help="Stage public pre-patch inputs only")
    args = parser.parse_args()
    if args.early_only:
        args.profile = args.profile or ["G0H", "G3H"]
        if not all(profile.endswith("H") for profile in args.profile):
            parser.error("Early rejection applies only to hold")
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
        for profile in args.profile or PROFILES:
            parent = output / profile / "parent"
            materialize_parent(parent, profile[:2])
            for condition in conditions:
                directory = parent.parent / condition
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
                    for fault in [*mutations(profile, condition), *regressions(profile, condition)]:
                        records.append(candidate(db, parent, profile, condition, args.patches, directory / fault[0], fault))
        write(output / "matrix.json", dict(cases=records, image=db.image_id))
        if not all(record["passed"] for record in records):
            raise SystemExit(1)
        db.report(records)


if __name__ == "__main__":
    main()
