"""Compare prepared Order Details readers or partition collations with conventional C#."""

from hashlib import sha256

from cohesive_evals.evidence import read_json
from cohesive_evals.order_details.experiments import (
    ADAPTER,
    REGISTRY,
    PreparedStudy,
)
from cohesive_evals.order_details.fixture import (
    AUTO_PREPARE_MIN_USAGES,
    COUNTS,
    indexed_layout,
    plan_nodes,
)
from cohesive_evals.order_details.sampling import (
    BATCH,
    WARM,
    check_guards,
    check_protocol,
    measure,
    schedule,
    stage_evidence,
)
from cohesive_evals.paired import (
    TRIALS,
    batch_medians,
    compare,
    metrics,
    paired_summary,
)
from cohesive_evals.postgres import IMAGE

SERVER_VERSION = IMAGE.rsplit(":", 1)[1].split("-", 1)[0]


def comparison(out):
    """Verify a recorded comparison against its recipe before reading trial data."""
    sdk = read_json(out / "sdk.json")
    experiment = REGISTRY.get(sdk.get("experiment"))
    if not experiment or not isinstance(experiment.study, PreparedStudy):
        raise ValueError("Unknown prepared comparison")
    spec = experiment.study
    # Published pairs are clean Git exports. The earlier single-revision builds
    # must retain the source edits that distinguished them from their base.
    requires_edits = not spec.baseline
    if (
        not isinstance(sdk["changes"], dict)
        or sdk["revision"] != spec.revision
        or sdk.get("baseline", "") != spec.baseline
        or tuple(sdk["labels"]) != spec.labels
        or bool(sdk["changes"]) != requires_edits
    ):
        raise ValueError("Unexpected SDK revisions or reader labels")
    return spec


def cases(out):
    """Return the fixture keys for a recorded comparison."""
    return comparison(out).keys


def collect(root, out, engine, *, reverse_start=False):
    """Verify each response against shared references across fresh host sets."""
    study = comparison(root)
    if study.plans and engine != "native":
        raise ValueError("Partition comparison requires native PostgreSQL")
    stage_evidence(root, out, "readers.json")
    reference = {}
    for name in TRIALS:
        folder = out / name
        folder.mkdir()
        measure(
            root,
            folder,
            engine,
            True,
            reference,
            study.labels,
            wire=True,
            keys=study.keys,
            inspect_plans=study.plans,
            rounds=study.rounds,
            sessions=study.sessions,
            reverse_start=reverse_start,
            snapshots=True,
        )


def check_lookup(sql, expected, archived, snapshot=None):
    """Check the exact archived statement or live server and SDK source evidence."""
    digest = sha256(sql.encode()).hexdigest()
    if archived:
        if digest != expected.sql_sha256:
            raise ValueError("Unexpected archived lookup SQL")
    else:
        if not snapshot or snapshot.get("statementSha256") != digest:
            raise ValueError("Prepared statement disagrees with explained lookup")
        tables = sorted(expected.tables)
        if snapshot.get("sources") != tables:
            raise ValueError("Unexpected PostgreSQL lookup sources")
        if snapshot.get("mapped") != (tables if expected.sdk_mapping else None):
            raise ValueError("Unexpected SDK lookup sources")
    if snapshot is not None and snapshot.get("types") != ",".join(expected.types):
        raise ValueError("Unexpected lookup parameter types")


def checked_hosts(data, study):
    """Check one prepared execution per timed request before comparing stable inputs."""
    engine = data["engine"]
    if engine not in ("pglite", "native"):
        raise ValueError("Unknown database engine")
    expected = study.lookups
    leases = {label: study.rounds * len(study.keys) * BATCH for label in study.sessions}
    if data.get("sessionCalls", {}) != leases:
        raise ValueError("Unexpected session call counts")
    result = {}
    for label, raw in data["hosts"].items():
        if label not in expected:
            raise ValueError("Unexpected reader label")
        host = dict(raw)
        # Earlier WebAssembly trials recorded protocol frames alone.
        if engine == "pglite" and "before" not in host and "after" not in host:
            (sql,) = host["initial"]["statements"]
            check_lookup(sql, expected[label], study.archived)
            result[label] = host
            continue
        if "before" not in host or "after" not in host:
            raise ValueError("Missing prepared statement snapshot")
        before, after = host.pop("before").copy(), host.pop("after").copy()
        start = [before.pop(k) for k in ("generic", "custom")]
        end = [after.pop(k) for k in ("generic", "custom")]
        calls = BATCH * sum(
            reader == label
            for reader, _ in schedule(study.labels, study.keys, study.rounds)
        )
        if (
            before != after
            or min(start) < 0
            or sum(start) < WARM - AUTO_PREPARE_MIN_USAGES
            or any(b < a for a, b in zip(start, end, strict=True))
            or sum(end) - sum(start) != calls
        ):
            raise ValueError("Prepared execution count mismatch")
        check_lookup(before["sql"], expected[label], study.archived, before)
        if study.sessions and before["statementSha256"] != expected[label].sql_sha256:
            raise ValueError("Unexpected session statement")
        if engine == "native":
            image = host["version"]
            if not before["server"].startswith(
                f"PostgreSQL {SERVER_VERSION} "
            ) or not image.startswith("sha256:"):
                raise ValueError("Unexpected native server or image")
        elif (
            before["sql"] != host["initial"]["statements"][0]
            or before["server"] != host["version"]
        ):
            raise ValueError("PostgreSQL session disagrees with captured protocol")
        host["lookup"] = before
        result[label] = host
    return result


def check_hosts(out, hosts, engine, study):
    """Require matched fixtures and binaries, allowing only the selected treatment."""
    manifest = read_json(out / "readers.json")
    candidate = study.labels[-1]
    if tuple(hosts) != study.labels:
        raise ValueError("Unexpected reader labels")
    base = hosts[candidate]
    check_guards(out, engine, base, study.labels)
    keys = study.keys
    for label, host in hosts.items():
        if (
            host["seed"] != base["seed"]
            or host["version"] != base["version"]
            or host["layout"] != indexed_layout(label)
        ):
            raise ValueError("Unexpected query or fixture")
        if engine == "native":
            continue
        check_protocol(host, True)
        if host["initial"]["executes"] != 1 or len(host["initial"]["statements"]) != 1:
            raise ValueError("Unexpected initial SQL")
        for key in keys:
            wire = host["transfer"][key]
            if (
                wire["rows"] != COUNTS[key]
                or wire["rowBytes"] != base["transfer"][key]["rowBytes"]
                or wire["commands"][-1] != f"SELECT {COUNTS[key]}"
            ):
                raise ValueError("Invalid result transfer")
    if study.plans and engine != "native":
        raise ValueError("Partition comparison requires native PostgreSQL")
    check_readers(manifest, hosts, study)


def check_readers(manifest, hosts, study):
    """Require pinned SDKs with only the declared adapter and query differences."""
    _, control, candidate = study.labels
    base = hosts[candidate]
    expected = {
        label: {**reader, "adapterSha256": hosts[label]["binaries"][ADAPTER]}
        for label, reader in study.readers.items()
    }
    if manifest != expected:
        raise ValueError("Wrong reader configuration")
    prior = hosts[control]
    digest = prior["binaries"][ADAPTER]
    # When the SQL itself is the treatment, both statements must match their
    # independent references. All other snapshot fields must still agree.
    if study.lookups[control].sql_sha256 != study.lookups[candidate].sql_sha256:
        for label in (control, candidate):
            if (
                hosts[label]["lookup"]["statementSha256"]
                != study.lookups[label].sql_sha256
            ):
                raise ValueError(f"Unexpected lookup SQL for {label}")
        prior = {
            **prior,
            "lookup": {
                **prior["lookup"],
                # Both parameter vectors passed their own exact recipe checks.
                "types": base["lookup"]["types"],
                "sql": base["lookup"]["sql"],
                "statementSha256": base["lookup"]["statementSha256"],
            },
        }
    if (digest == base["binaries"][ADAPTER]) != study.same_adapter or prior != {
        **base,
        "binaries": {**base["binaries"], ADAPTER: digest},
    }:
        raise ValueError("Unmatched reader builds or queries")


def partition_scans(plans, lookups):
    """Check live collations and cardinalities, returning each reader's order scan.

    The access path is an observation. A planner that chooses a different scan
    on a fresh run must still be able to produce an honest timing report.
    """
    if set(plans) != set(lookups):
        raise ValueError("Missing or unexpected partition plan")
    scans = {}
    for label, lookup in lookups.items():
        collation = lookup.partition_collation
        entry = plans[label]
        (explanation,) = entry["plan"]
        root = explanation["Plan"]
        relations = {
            n["Relation Name"] for n in plan_nodes(root) if "Relation Name" in n
        }
        partitions = entry["partitions"]
        if isinstance(partitions, dict):
            if not relations.issubset(partitions) or set(partitions.values()) != {
                collation
            }:
                raise ValueError(f"Wrong partition collations for {label}")
        elif partitions != (
            ",".join([collation] * len(relations)) if collation else None
        ):
            raise ValueError(f"Wrong partition collations for {label}")
        (scan,) = [
            n for n in plan_nodes(root) if n.get("Relation Name", "").endswith("orders")
        ]
        if (
            root["Actual Rows"] != COUNTS["small"]
            or root["Actual Loops"] != 1
            or scan["Actual Rows"] != 1
            or scan["Actual Loops"] != 1
        ):
            raise ValueError(f"Unexpected order lookup cardinality for {label}")
        scans[label] = scan
    return scans


def report(out):
    """Verify balanced trials, retaining latency ratios paired by rotation and CPU counters."""
    first = read_json(out / "first/prepared.json")
    engine = first["engine"]
    study = comparison(out)
    conventional, control, candidate = study.labels
    against_control, against_conventional, control_ratio = study.ratios
    keys = study.keys
    hosts = checked_hosts(first, study)
    check_hosts(out, hosts, engine, study)
    times = {key: {label: [] for label in study.labels} for key in keys}
    trials = {}
    for trial in TRIALS:
        data = read_json(out / trial / "prepared.json")
        if study.plans:
            partition_scans(read_json(out / trial / "plans.json"), study.lookups)
        samples = data["samples"]
        if (
            checked_hosts(data, study) != hosts
            or not data["prepared"]
            or data["engine"] != engine
            or [(s["label"], s["key"]) for s in samples]
            != list(schedule(study.labels, keys, study.rounds))
        ):
            raise ValueError("Changed input or unbalanced batches")
        trials[trial] = {}
        for key in keys:
            trials[trial][key] = {}
            for label in study.labels:
                trials[trial][key][label] = metrics(
                    samples, label, key, True, count=BATCH
                )
                times[key][label].extend(batch_medians(samples, label, key))
    return {
        **(
            {"engine": engine, "server": hosts[candidate]["lookup"]["server"]}
            if "lookup" in hosts[candidate]
            else {}
        ),
        "trials": trials,
        "comparisons": {
            key: {
                **paired_summary(
                    row,
                    candidate,
                    {against_control: control, against_conventional: conventional},
                ),
                control_ratio: compare(row[control], row[conventional]),
            }
            for key, row in times.items()
        },
    }
