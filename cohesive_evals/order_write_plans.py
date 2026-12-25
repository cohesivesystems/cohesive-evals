"""Sample actual PostgreSQL placement plans and isolate costs in the captured write SQL."""

import argparse
import gzip
import json
import subprocess
from pathlib import Path
from statistics import median

from cohesive_evals import order_batching as batching
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import matrix

OPTIONS = (
    "-c",
    "shared_preload_libraries=pg_stat_statements,auto_explain",
    "-c",
    "pg_stat_statements.track_planning=on",
    "-c",
    "auto_explain.log_min_duration=0",
    "-c",
    "auto_explain.log_format=json",
    "-c",
    "auto_explain.log_analyze=on",
    "-c",
    "auto_explain.log_buffers=on",
    "-c",
    "auto_explain.sample_rate=0.015",
)


def sample(client, folder, study):
    """Measure the shared run and retain sampled plans together with all server counters."""
    with (
        matrix.runner("direct", []) as linux,
        matrix.verification_run(
            folder, "writes", matrix.WrongResult, server_args=OPTIONS
        ) as db,
    ):
        psql = ("docker", "exec", db.container, "psql", "-U", "postgres", "-Atc")
        matrix.capture(*psql, "CREATE EXTENSION pg_stat_statements")
        data = matrix.execute(linux, db, client, "0", "128", "12", "False")
        list(batching.checked(data, 0, False, study))
        query = """SELECT json_agg(s) FROM (
            SELECT query, calls, plans, total_plan_time, total_exec_time, rows,
                   shared_blks_hit, wal_bytes FROM pg_stat_statements
            WHERE query ~* '^(WITH w0|INSERT INTO|UPDATE )' ORDER BY calls DESC
        ) s"""
        stats = json.loads(matrix.capture(*psql, query))
        logs = subprocess.check_output(
            ["docker", "logs", db.container], stderr=subprocess.STDOUT, text=True
        )
        plans = []
        for chunk in logs.split("plan:\n")[1:]:
            plan, _ = json.JSONDecoder().raw_decode(chunk.lstrip())
            if (
                plan["Plan"].get("Operation") in ("Insert", "Update")
                or "WITH w0" in plan["Query Text"]
            ):
                plans.append(plan)
        return {
            "image": db.image_id,
            "client": sha(client),
            "options": OPTIONS,
            "stats": stats,
            "plans": plans,
            "commands": data["commands"],
        }


def variants(sql):
    """Derive diagnostic variants from the exact captured SDK statement, never for production."""
    prefix, sep, counts = sql.partition(" SELECT (SELECT count(*)")
    conflict = ' ON CONFLICT ("tenant", "id") DO NOTHING'
    if not sep or prefix.count(conflict) != 3:
        raise ValueError("Unexpected write shape")
    lookup = (
        " SELECT COALESCE("
        + ", ".join(f"(SELECT {i + 1}::bigint FROM w{i})" for i in reversed(range(4)))
        + ", 0)"
    )
    plain = prefix.replace(conflict, "")
    unlinked = plain
    for i in range(3):
        unlinked = unlinked.replace(f" FROM w{i} WHERE TRUE", "")
    return {
        "baseline": sql,
        "plain": plain + sep + counts,
        "unlinked": unlinked + sep + counts,
        "lookup": plain + lookup,
    }


def script(queries):
    """Prepare once and rotate four 128-order arms per round in a single backend."""
    yield "CREATE EXTENSION pg_stat_statements; SET plan_cache_mode=force_generic_plan;"
    types = "text,text,int,int,bigint,xid,text,text,text,int,text,text,text,text,int,text,text,text,int,text"
    for name, sql in queries.items():
        yield f"PREPARE {name}({types}) AS {sql};"
    for n in range(-2, 12):
        for offset in (0, 1, 3, 2):
            name = list(queries)[(n + offset) % 4]
            yield "TRUNCATE stock,orders,reservations,outbox;"
            yield "INSERT INTO stock VALUES ('sku0','local',384,0,0);"
            yield "SELECT pg_stat_statements_reset();"
            for i in range(128):
                values = f"'o{i}', 'local', 'sku0', {1 + i % 3}"
                yield "BEGIN;"
                yield "SELECT xmin AS fence FROM stock FOR UPDATE \\gset"
                yield f"""EXECUTE {name}('sku0','local',{380 - i},{i + 1},{i + 1},:'fence',
                    {values},'Submitted',{values},{values},'OrderPlaced');"""
                yield "COMMIT;"
            yield f"""SELECT json_build_object('arm','{name}','round',{n},'calls',calls,
                'rows',rows,'planUs',total_plan_time*1000/calls,'execUs',total_exec_time*1000/calls,
                'hits',shared_blks_hit,'wal',wal_bytes)
                FROM pg_stat_statements WHERE query LIKE 'PREPARE {name}(%';"""


def run(folder, sql, schema):
    """Run isolated SQL and reject missing or partial successful prefixes."""
    queries = variants(sql)
    with matrix.verification_run(
        folder,
        "chain",
        matrix.WrongResult,
        server_args=(
            "-c",
            "shared_preload_libraries=pg_stat_statements",
            "-c",
            "pg_stat_statements.track_planning=on",
        ),
    ) as db:
        raw = subprocess.check_output(
            [
                "docker",
                "exec",
                "-i",
                db.container,
                "psql",
                "-qAtX",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                "postgres",
            ],
            input=schema + "\n" + "\n".join(script(queries)) + "\n",
            text=True,
        )
        lines = raw.splitlines()
        rows = [json.loads(line) for line in lines if line.startswith("{")]
        if len(rows) != 56 or lines.count("4") != 56 * 128:
            raise matrix.WrongResult("Incomplete write ablation")
        return {"image": db.image_id, "queries": queries, "samples": rows}


def server_cost(stats, guarded):
    """Sum per-statement server means. EF sends three inserts and an update in a single dispatch."""
    sdk = [
        r
        for r in stats
        if r["query"].startswith("WITH w0 AS (UPDATE")
        and ("ON CONFLICT" in r["query"]) == guarded
    ]
    ef = []
    for start in (
        "INSERT INTO orders (",
        "INSERT INTO outbox (",
        "INSERT INTO reservations (",
        "UPDATE stock SET available = ",
    ):
        matches = [r for r in stats if r["query"].startswith(start)]
        if len(matches) != 1:
            raise ValueError("Unexpected EF statement")
        ef.extend(matches)
    if len(sdk) != 1 or any(
        r["calls"] < matrix.COUNT * matrix.ROUNDS for r in sdk + ef
    ):
        raise ValueError("Incomplete write counters")
    return {
        arm: {
            key: sum(r[key] * 1000 / r["calls"] for r in rows)
            for key in ("total_plan_time", "total_exec_time")
        }
        for arm, rows in (("sdk", sdk), ("ef", ef))
    }


def paired(server, sql):
    """Require the full rotated schedule before comparing execution and WAL per command."""
    queries = variants(sql)
    if server["queries"] != queries or len(server["samples"]) != 56:
        raise ValueError("Unexpected diagnostic statements or sample count")
    samples = iter(server["samples"])
    rows = {name: [] for name in queries}
    for n in range(-2, 12):
        for offset in (0, 1, 3, 2):
            name = list(queries)[(n + offset) % 4]
            row = next(samples)
            if (row["arm"], row["round"], row["calls"], row["rows"]) != (
                name,
                n,
                128,
                128,
            ):
                raise ValueError("Incomplete prepared write round")
            if n >= 0:
                rows[name].append(row)
    return {
        name: {
            "execUs": median(r["execUs"] for r in arm),
            "overPlainUs": median(
                a["execUs"] - b["execUs"]
                for a, b in zip(arm, rows["plain"], strict=True)
            ),
            "walBytes": median(r["wal"] / 128 for r in arm),
            "bufferHits": median(r["hits"] / 128 for r in arm),
        }
        for name, arm in rows.items()
    }


PROFILES = {"prior": "after", "final": "commands"}


def summarize(folder, probe, builds=None):
    """Match each plan archive to the client and SQL of its native instrumented run."""
    costs = {}
    writes = {}
    for name, key in PROFILES.items():
        data = json.loads(gzip.decompress((folder / f"{name}.json.gz").read_bytes()))
        study = batching.STUDIES[key]
        source = (
            builds[name] / "profile/results"
            if builds
            else probe / study.folder / "profile"
        )
        if read_json(source / "inputs.json")["sdk"] != study.revision:
            raise ValueError("Unexpected plan driver revision")
        reference = matrix.verified_trials(
            source, probe / "matrix", batching.patches(probe, study), batching.TRIALS
        )["first"]
        if (
            data["client"] != reference["client"]
            or data["commands"] != reference["commands"]
            or data["image"] != reference["postgresImage"]
            or tuple(data["options"]) != OPTIONS
        ):
            raise ValueError("Wrong native plan source")
        writes[name] = data["commands"]["sdk"][-1]
        if not any(
            p["Query Text"] == writes[name] and p["Plan"]["Actual Rows"] == 1
            for p in data["plans"]
        ):
            raise ValueError("Missing executed write plan")
        costs[name] = server_cost(data["stats"], name == "prior")
        if name == "final":
            costs["guarded"] = server_cost(data["stats"], True)
    server = read_json(folder / "server.json")
    if (
        server["image"] != data["image"]
        or variants(writes["prior"])["plain"].replace(" WHERE TRUE", "")
        != writes["final"]
    ):
        raise ValueError("The candidate changed the guard chain")
    return {
        "serverUs": costs,
        "variants": paired(server, writes["prior"]),
        "hashes": {
            p.name: sha(p)
            for p in sorted(folder.glob("*.json*"))
            if p.name != "summary.json"
        },
    }


def collect(probe, work, builds):
    """Resample using the two command-profile builds, then isolate the original write in psql."""
    work.mkdir()
    folder = work / "plans"
    folder.mkdir()
    for name, build in builds.items():
        client = matrix.build_output(build / "matrix")
        if (
            matrix.binaries(client)
            != read_json(build / "profile/results/inputs.json")["binaries"]
        ):
            raise ValueError("Rebuilt command profile does not match its assemblies")
        data = sample(client, work / name, batching.STUDIES[PROFILES[name]])
        (folder / f"{name}.json.gz").write_bytes(
            gzip.compress(json.dumps(data).encode(), mtime=0)
        )
        if name == "prior":
            # Use the fixture's CREATE statements, with no application or EF initialization.
            schema = (probe / "matrix/Fixture.cs").read_text().split('"""')[1]
            dump(
                folder / "server.json",
                run(work / "chain", data["commands"]["sdk"][-1], schema),
            )
    return folder


def main():
    """Replay archived counters by default or collect with both native drivers and a fresh folder."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument(
        "--collect", nargs=3, type=Path, metavar=("WORK", "PRIOR_BUILD", "FINAL_BUILD")
    )
    args = parser.parse_args()
    if args.collect:
        work, prior, final = args.collect
        builds = {"prior": prior.resolve(), "final": final.resolve()}
        folder = collect(args.probe, work, builds)
        dump(folder / "summary.json", summarize(folder, args.probe, builds))
    else:
        folder = args.probe / "primary/plans"
        if summarize(folder, args.probe) != read_json(folder / "summary.json"):
            raise ValueError("Stale PostgreSQL write profile")
        print("Verified PostgreSQL plans and prepared write comparisons")


if __name__ == "__main__":
    main()
