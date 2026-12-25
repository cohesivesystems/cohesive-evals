"""Grade a single committed Lean mixed-store profile on disposable loopback databases."""
import argparse
from importlib import import_module, util
import json
from pathlib import Path
import subprocess
import sys

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture
from mixed_build import HERE, PROFILES, REFERENCE, verify

qualify = import_module("benchmarks.order-fulfillment.durability.lean-rust.qualify")
capacity = qualify.capacity
expect = capacity.expect
invariants = qualify.invariants
suite = qualify.suite

IMAGE = "mcr.microsoft.com/cosmosdb/linux/azure-cosmos-emulator:vnext-EN20260810"
DIGEST = "sha256:6ce44ed4ac69cf69a6cb7982d0536cfaa22696172168fc9fe9a722a189d38f99"
INVENTORY = "example/inventory"
BASE = HERE.parent / "lean-rust"
FACTS = HERE.parents[1] / "tasks/checkpoint/lean-rust/evidence/invariants.json"


def inputs(*additional):
    """Pin the independent model, paired observations and PostgreSQL control."""
    return qualify.verifier_inputs(
        Path(__file__), BASE / "report.json", BASE / "prepare.py", FACTS, *additional)


def transport(build):
    """Load only this verified build's gateway and isolate its standalone SDK imports."""
    spec = util.spec_from_file_location("realization", build / "rust/examples/realization.py")
    sdk = util.module_from_spec(spec)
    # The pinned script imports its sibling check.py and Lean test helpers by bare name.
    search = sys.path.copy()
    helpers = ("check", "Live", "Aggregates", "Placement")
    prior = {name: sys.modules.pop(name) for name in helpers if name in sys.modules}
    try:
        spec.loader.exec_module(sdk)
    finally:
        sys.path[:] = search
        for name in helpers:
            sys.modules.pop(name, None)
        sys.modules.update(prior)
    return sdk


def routes(profile, keys):
    """Predict physical Cosmos keys from the fixture, without reading deployment output."""
    if profile == "Mixed":
        return {"local": keys}
    if profile == "BySku":
        return {key: [key] for key in keys}
    if profile == "ByScopeSku":
        return {json.dumps(["local", key], separators=(",", ":"), ensure_ascii=False): [key]
                for key in keys}
    raise ValueError(profile)


def documents(gateway, layout):
    """Read actual provider items outside the application and check ownership and receipts."""
    docs = {}
    seen = set()
    for partition, keys in layout.items():
        doc = gateway.read(partition)
        if doc is None:
            raise capacity.RequirementFailure("missing inventory item", partition)
        expect(doc["partitionKey"], partition, "Cosmos route")
        value = doc["value"]
        expect([key for key, _ in value["rows"]], keys, "inventory membership")
        for key, row in value["rows"]:
            expect((row["sku"], row["partition"]), (key, "local"), "inventory identity")
        expect(value["version"], len(value["receipts"]) + 1, "item version")
        for instance, step, receipt in value["receipts"]:
            expect(receipt["root"], INVENTORY, "receipt authority")
            expect(receipt["key"] in keys, True, "receipt partition")
            expect((instance, step) in seen, False, "duplicate inventory occurrence")
            seen.add((instance, step))
        docs[partition] = doc
    return docs


def facts(result, gateway, layout, seed):
    """Use separate observations after completion. PostgreSQL must have no stock rows."""
    expect(result["inventory"], [], "inventory leaked to PostgreSQL")
    docs = documents(gateway, layout)
    result["inventory"] = sorted(
        [dict(sku=key, available=row["available"]) for doc in docs.values()
         for key, row in doc["value"]["rows"] if key.startswith(f"inv-{seed}-")],
        key=lambda row: row["sku"])
    return result


def ownership(case, profile):
    """Inspect SQL independently of HTTP, including defaults and ordered partition keys."""
    order = "ARRAY['local']" if profile == "Mixed" else "ARRAY[key]"
    line = "ARRAY['local']" if profile == "Mixed" else "ARRAY['local',key]"
    actual = case.observe(f"""SELECT json_build_object(
        'orders', bool_and(route={order}) FILTER (WHERE root='example/order'),
        'reservations', bool_and(route={line}) FILTER (WHERE root='example/reservation'),
        'inventory', count(*) FILTER (WHERE root='example/inventory'),
        'inventoryReceipts', (SELECT count(*) FROM cohesive.receipts WHERE root='example/inventory'),
        'localReceipts', (SELECT count(*) FROM cohesive.receipts)) FROM cohesive.entities""")
    expect(actual["orders"], True, "order routes")
    expect(actual["reservations"], True, "reservation routes")
    expect(actual["inventory"], 0, "PostgreSQL stock rows")
    expect(actual["inventoryReceipts"], 0, "PostgreSQL stock receipts")
    expect(actual["localReceipts"] > 0, True, "missing PostgreSQL receipts")
    return actual


def inspect(command, env, reason=None):
    """Require a clean live inspection or one exact refusal from a negative control."""
    result = subprocess.run([*command, "--inspect-infra"], env=env, capture_output=True,
                            timeout=45, text=True)
    if reason:
        expect(result.returncode != 0 and reason in result.stderr, True, reason)
        return
    result.check_returncode()
    return json.loads(result.stdout)


def faults(build, gateway, layout, initial, command, env):
    """Challenge conditional publication, replay on reconnect and bounded read acquisition."""
    before = documents(gateway, layout)
    partition = next(iter(layout))
    stale = initial[partition]
    expect(stale["_etag"] != before[partition]["_etag"], True, "stale write precondition")
    code, _ = gateway.call("PUT", "docs", gateway.item,
                           dict(id="aggregate", partitionKey=partition, value=stale["value"]),
                           stale["_etag"], partition)
    expect(code, 412, "stale ETag")
    expect(gateway.read(partition), before[partition], "stale write changed stock")
    # Only the SDK's private direct-occurrence probe can retry the same mutation
    # after losing the provider response. This is not workflow recovery.
    gateway.lose_reply = True
    result = capture(build / "probe", "--ignored", "live_mixed_replay",
                     env=dict(env, COHESIVE_STORAGE_TEST_MODEL=str(command[1]),
                              COHESIVE_STORAGE_TEST_URL=env["COHESIVE_POSTGRES_URL"]))
    expect("1 passed" in result and not gateway.lose_reply, True, "lost response probe")
    after = documents(gateway, layout)
    delta = sum(after[k]["value"]["version"] - before[k]["value"]["version"] for k in layout)
    expect(delta, 1, "duplicate publication after reconnect")
    refusals = []
    if len(layout) > 1:
        sibling = list(after.values())[1]
        for mode, reason in (("missing", "read unavailable"), ("sibling", "wrong Cosmos scope"),
                             ("changed", "snapshot changed")):
            reads = 0

            def intercept(key, document):
                """Disturb a single observation without altering the emulator's stored item."""
                nonlocal reads
                if key == partition:
                    reads += 1
                    if mode == "missing":
                        return 404, {}
                    if mode == "sibling":
                        document = sibling
                    if mode == "changed" and reads == 2:
                        return 200, dict(etag=document["_etag"] + "-changed", value=document["value"])
                return 200, dict(etag=document["_etag"], value=document["value"])

            gateway.fault = intercept
            try:
                inspect(command, env, reason)
                refusals.append(mode)
            finally:
                gateway.fault = None
        inspect(command, env)
    return dict(staleWrite=code, replayPublications=delta, rejectedScans=refusals)


def public(case, url, layout, gateway):
    """Compare the complete public trace with both paired hosts and the PostgreSQL pin."""
    observations = suite.exercise(url)
    path = case.folder / "observations.json"
    dump(path, observations)
    for arm in ("conventional", "cohesive"):
        baseline = qualify.ROOT / "pilot" / arm / "evidence/observations.json"
        expect(observations, read_json(baseline), arm + " G0")
    control = read_json(BASE / "report.json")["conditions"]["regression"]
    expect(sha(path), control["observations"], "PostgreSQL public equivalence")
    docs = documents(gateway, layout)
    receipts = [receipt for doc in docs.values() for _, _, receipt in doc["value"]["receipts"]]
    # G0 tries an oversized debit before a separate order conflict. Rejected
    # decisions also leave receipts, but only the latter needs compensation.
    reserve, release = "fulfillment/reserve", "fulfillment/release"
    expected = {
        "success-sku": [(reserve, True, 3)],
        "insufficient-sku": [(reserve, False, 5)],
        "submitted-sku": [(reserve, False, 5), (reserve, True, 3), (release, True, 5)],
    }
    actual = {}
    for receipt in receipts:
        decision = receipt["decision"]
        actual.setdefault(receipt["key"], []).append(
            (receipt["operation"], decision["applied"], decision["after"]["available"]))
    expect(actual, expected, "Cosmos debit and compensation history")
    return dict(checks=len(observations), observations=sha(path), inventoryReceipts=len(receipts))


def exercise(db, build, sdk, profile, phase, artifact):
    """Give G0 and the conservation workload independent stores and the same executable."""
    seed = suite.SEED if phase == "public" else invariants.fixture()
    keys = [row["sku"] for row in seed["inventory"]]
    layout = routes(profile, keys)
    db.condition = phase + " setup"
    with qualify.Scenario(db, build, phase, model=artifact.name) as case:
        gateway = sdk.Gateway(case.enter_context(sdk.emulator()))
        inventory = case.enter_context(sdk.serve(gateway))
        case.seed(seed, extra_env={"COHESIVE_INVENTORY_PORT": inventory})
        command = case.command()
        if phase == "public":
            missing = case.env.copy()
            del missing["COHESIVE_INVENTORY_PORT"]
            inspect(command, missing, "missing Cosmos connection")
        db.condition = phase + " placement"
        initial = documents(gateway, layout)
        if profile != "Mixed":
            expect(gateway.read("local", "directory")["value"]["keys"], keys, "seed directory")
        live = inspect(command, case.env)
        remote, = live["secondary"]
        expect((remote["subject"], remote["resource"]), (INVENTORY, "inventory"), "secondary")
        expect(bool(remote["rule"]["assumptions"]), True, "provider assumptions")
        expect("retainedReceipts" in remote["rule"]["features"], True, "receipt retention")
        expect(live["deployment"]["witnesses"], read_json(artifact)["model"]["witnesses"], "witnesses")
        db.condition = phase
        client = case.launch()
        try:
            if phase == "public":
                result = public(case, client.url, layout, gateway)
            else:
                traces = invariants.exercise(
                    suite.Client, client.url,
                    lambda index: facts(case.facts(index), gateway, layout, index), case.folder)
                dump(case.folder / "invariants.json", traces)
                expect(traces, read_json(FACTS), "PostgreSQL settled facts")
                result = dict(invariants=sha(case.folder / "invariants.json"),
                              commands=sum(t["commands"] for t in traces))
        except capacity.RequirementFailure:
            raise
        except AssertionError as error:
            raise capacity.RequirementFailure(phase, str(error)) from error
        case.kill()
        result.update(sql=ownership(case, profile), partitions=len(layout))
        if phase == "public":
            db.condition = "conditional writes and replay"
            result.update(faults(build, gateway, layout, initial, command, case.env),
                          witnesses=live["deployment"]["witnesses"], rule=remote["rule"])
        return result


def grade(build, output, profile):
    """Publish evidence only after both workloads and a second provenance check pass."""
    if not __debug__:
        raise RuntimeError("Run without Python optimization")
    with verification_run(output, "mixed", capacity.RequirementFailure) as db:
        db.condition = "setup"
        manifest = verify(build)
        sources = inputs()
        sdk = transport(build)
        image = emulator_image()
        artifact = build / (profile + ".cohesive")
        reference = read_json(build / (REFERENCE + ".cohesive"))
        candidate = read_json(artifact)
        expect(candidate["model"]["program"], reference["model"]["program"], "same application")
        expect(candidate["sha256"] != reference["sha256"], True, "distinct deployment")
        expect(candidate["model"]["infrastructure"]["processes"], "hostLocal", "admission scope")
        results = {}
        for phase in ("public", "inventory"):
            results[phase] = exercise(db, build, sdk, profile, phase, artifact)
            print(profile, phase, "passed", flush=True)
        if verify(build) != manifest or inputs() != sources or image != emulator_image():
            raise ValueError("Build, verifier or emulator changed during qualification")
        db.report(dict(build=manifest, inputs=sources, profile=profile, cosmosImage=image, **results))


def emulator_image():
    """Reject a retagged emulator before the SDK starts its loopback fixture."""
    image = json.loads(capture("docker", "image", "inspect", IMAGE))[0]
    if IMAGE.split(":")[0] + "@" + DIGEST not in image["RepoDigests"]:
        raise ValueError("Unqualified Cosmos emulator image")
    return dict(tag=IMAGE, digest=DIGEST, id=image["Id"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("profile", choices=PROFILES)
    args = parser.parse_args()
    grade(args.build.resolve(), args.output.resolve(), args.profile)
