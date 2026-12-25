"""Seal a live I8 handoff and qualify C1 on that arm's application, database and source history."""

import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import shutil

from c1_checks import CLOCK, HERE, dispatch, exercise, first, i7, i8, require, serve
from parent import verify_parent
from author_database import POSTGRES_ENV, carried_database
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.sandbox import files
from grade_release import DOTNET, compiled_host
from intake_checks import submit
from preview_release import NODE

NATIVE_SOURCE = "cb6e8bc0c2dccd9cc89d72bf225962047f2cef0503f5deaa0190bd033451b30a"
IMAGE = "sha256:938d3bdd8bd30fa2441299a70fb851ab85b972ba3b806a5716355e34f9333234"


def digest(work):
    """Use the transfer campaign's source digest without loading its unrelated grader modules."""
    return hashlib.sha256(json.dumps(files(work), sort_keys=True).encode()).hexdigest()


class BuildFailure(RuntimeError):
    """A candidate did not compile, so no behavioral check was evaluated."""


@contextmanager
def application(work, arm, snapshot, expected, final, *, upgrade=False):
    """Use disconnected fixtures. Change credentials on upgrade and keep the same persisted orders."""
    tokens = i8.credentials()
    env = tokens | i7.ENV | dict(Coverage__Now=str(CLOCK if upgrade else i8.NOW),
                                Coverage__Manifest=json.dumps(dispatch() if upgrade else i8.manifest()))
    options = {}
    runtime = DOTNET
    if arm == "alchemy":
        env.update(POSTGRES_ENV)
        options["image"] = IMAGE
        runtime = NODE
    with compiled_host(work, runtime=runtime, environment=env, **options) as (host, build):
        if build.returncode:
            raise BuildFailure((build.stdout + build.stderr)[-1600:])
        with carried_database(host, snapshot, expected, final_dump=final) as db:
            yield host, db, runtime, tokens


def ingest(host, db, tokens):
    """Reach the I8 opening on the native host via partner orders, live feeds and I6 repairs."""
    i8.intake.sql(db, "INSERT INTO inventory(sku, available) VALUES ('sample-stock',7)")
    with i7.live(host) as get, i7.prior.site(host) as post, serve(host, runtime=NODE):
        keys = {}
        for partner in (i8.GET, i8.POST):
            payload = dict(externalId="ext-17", revision=1, sku="sample-stock", quantity=2)
            result = submit(host, tokens[partner.replace("-", "_")], payload)
            require("initial/accepted", result[0], 200)
            keys[partner] = result[1]["orderId"]
            require("initial/replayed", submit(host, tokens[partner.replace("-", "_")], payload), result)
        first.await_event(host, get, "initial/live", ["live", 1, "idle"], 2, "live-0")
        for gate in range(5):
            i7.checks.await_idle(host, post, "initial/post", gate + 1, gate=gate)
        i7.formats.checks.check_source("opening/cartons", first.trace(post), "cartons", 0, 5)
    return keys


def check_parent(arm, source):
    """Check the prior grader's seal. Rebuilt archives have new dump hashes and local order IDs."""
    if arm == "alchemy":
        checkpoint = read_json(source / "checkpoint.json")
        if checkpoint["source"] != NATIVE_SOURCE or checkpoint["image"] != IMAGE:
            raise ValueError("Unexpected native remainder checkpoint")
        # The W1 staging helper renames the original work directory before applying webhook code.
        original = source / "parent" if (source / "parent").is_dir() else source / "work"
        if digest(original) != NATIVE_SOURCE:
            raise ValueError("Unexpected native remainder application")
        return original, source / "database.dump", checkpoint["databaseSha256"]

    pin = read_json(i8.HERE / f"{arm}-results.json")
    local = read_json(source / "results.json")
    for field in ("kind", "arm", "sdk", "application", "common", "binding", "inputs"):
        if local[field] != pin[field]:
            raise ValueError("Changed I8 evidence for " + field)
    if any(local["cases"][case]["kind"] != row["kind"] for case, row in pin["cases"].items()):
        raise ValueError("I8 regression or missing control")
    if files(source / "reference" / i8.PROJECT) != pin["application"]:
        raise ValueError("I8 application mismatch")
    if sha(source / "opening.json") != local["opening"]:
        raise ValueError("I8 order identity mismatch")
    return source / "reference", source / "idle.dump", local["snapshot"]


def prepare(arm, source, out):
    """Admit actual parent inputs and produce a branch-local source, order IDs and post-I8 dump."""
    work = out / "parent"
    original, snapshot, expected = check_parent(arm, source)
    shutil.copytree(original, work)
    if arm == "alchemy":
        i8.intake.history.overlay(work, HERE / "alchemy/ingestion.patch")
    else:
        keys = read_json(source / "opening.json")["actors"]
    archive = out / "parent.dump"
    with application(work, arm, snapshot, expected, archive) as (host, db, runtime, tokens):
        if arm == "alchemy":
            keys = ingest(host, db, tokens)
        verify_parent(host, runtime, tokens, keys)
    dump(out / "handoff.json", dict(arm=arm, source=digest(work), keys=keys, inherited=expected, parent=sha(archive)))


def qualify(parent, out, control=None):
    """Apply the reference only to its verified parent. Keep negative replays on disposable restores."""
    handoff = read_json(parent / "handoff.json")
    arm = handoff["arm"]
    if digest(parent / "parent") != handoff["source"]:
        raise ValueError("Changed I8 parent")
    work = out / "reference"
    shutil.copytree(parent / "parent", work)
    i8.intake.history.overlay(work, HERE / arm / "amendment.patch")
    if control:
        i8.intake.history.overlay(work, HERE / "controls" / (control + ".patch"))
    snapshot = out / "final.dump"
    with application(work, arm, parent / "parent.dump", handoff["parent"], snapshot, upgrade=True) as fixture:
        host, _, runtime, tokens = fixture
        grade = exercise(host, runtime, tokens, handoff["keys"])
    return grade | dict(arm=arm, parent=handoff["parent"], priorSource=handoff["source"],
                        source=digest(work), database=sha(snapshot))


def main():
    """Record the first named mismatch, separating missing prerequisites and build faults."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["cohesive", "conventional", "alchemy", "grade"])
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--control", choices=["overwrite", "note", "actor"])
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    result = dict(kind="setup")
    try:
        if args.mode == "grade":
            result = qualify(args.source.resolve(), out, args.control)
        else:
            prepare(args.mode, args.source.resolve(), out)
            result = dict(kind="passed", gate="parent")
    except i7.prior.WrongObservation as error:
        result = error.result if args.mode == "grade" else dict(kind="parent", failure=error.result)
    except BuildFailure as error:
        result = dict(kind="build", detail=str(error))
    finally:
        dump(out / "result.json", result)
        print(result, flush=True)
    raise SystemExit(result["kind"] != "passed")


if __name__ == "__main__":
    main()
