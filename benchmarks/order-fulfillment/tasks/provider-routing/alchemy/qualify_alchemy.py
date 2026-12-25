"""Compile the native Alchemy chain and run the existing warehouse and reservation oracles."""

import argparse
from contextlib import contextmanager
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import qualify_routing as p1
import fuzz_partner as wire
import verify_moves as moves
import verify_partner as v1
from author_database import POSTGRES_ENV
from preview_release import NODE
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.sandbox import files

# Dumps and search versions vary on a fresh replay. Fix the complete application tree.
SOURCE = "5e4cd8422ac4581b873db9468465daaae0659d4389be0be19f574f8b6b01c16e"
BUILD = v1.compiled_host
SERVE = v1.serve
REVIEWS = p1.TASKS / "reassignment/repairs/reviews.sql"


def launch(host, *, site=None):
    """Pass the same trusted site argument to Node using the existing PID, readiness and kill protocol."""
    runtime = NODE if site is None else replace(NODE, listen=("--PartnerSite", site))
    return SERVE(host, runtime=runtime)


@contextmanager
def native(image):
    """Substitute only build and launch commands in this process. Keep every HTTP and ledger assertion."""
    def build(work):
        """Use an offline Node image with the same locked packages as the source tree."""
        return BUILD(work, runtime=NODE, environment=POSTGRES_ENV, image=image)

    with (patch.object(v1, "compiled_host", build), patch.object(v1, "serve", launch),
          patch.object(moves, "serve", launch)):
        yield


def edit(work, name):
    """Apply one staged evolution, refusing missing or changed context."""
    subprocess.run(["git", "apply", "--no-index", str(HERE / name)], cwd=work, check=True)


def build_tests(host, build):
    """Reject build or inherited suite failures before any behavioral observations."""
    if build.returncode:
        raise RuntimeError("Build failed: " + build.stdout[-2500:] + build.stderr[-1000:])
    v1.command(host, "sh", "-ec", "node --test tests/*.test.js", timeout=90)


def stores(host, parent, pin, output):
    """Restore the paired warehouse stores and save both after the stage."""
    database = v1.carried_database(host, parent / "database.dump", pin["databaseSha256"], output / "database.dump")
    search = v1.warehouse_search(host, archive=parent / "search.tar.gz", digest=pin["searchSha256"],
                                 final_dump=output / "search.tar.gz")
    return database, search


def manifest(work, output):
    """Identify application sources and both cold-restore archives."""
    return dict(source=files(work), databaseSha256=sha(output / "database.dump"),
                searchSha256=sha(output / "search.tar.gz"))


def reassign(parent, output, image):
    """Run real committed moves and pause/replay checks to supply the three inherited reviews."""
    pin = read_json(parent / "checkpoint.json")
    identity = (pin["arm"], pin["task"], pin["mode"], pin["kind"])
    source = hashlib.sha256(json.dumps(pin["source"], sort_keys=True).encode()).hexdigest()
    if identity != ("alchemy-native", "search-cutover", "reference", "passed") or source != SOURCE:
        raise ValueError("Expected #345's qualified native search-cutover parent")
    if files(parent / "work") != pin["source"]:
        raise ValueError("Changed search application")
    work = output / "work"
    shutil.copytree(parent / "work", work)
    edit(work, "reviews.patch")
    shutil.copyfile(HERE / "reviews.ts", work / "src/reviews.ts")
    with v1.compiled_host(work) as (host, build):
        build_tests(host, build)
        v1.equal("dependency-lock", sha(work / "package-lock.json"),
                 v1.command(host, "sha256sum", "/opt/preview/package-lock.json").stdout.split()[0])
        database, search = stores(host, parent, pin, output)
        with database as db, search:
            v1.sql(db, REVIEWS.read_text())
            result = moves.exercise(host, db)
    dump(output / "checkpoint.json", dict(manifest(work, output), moves=result, image=image, parent=sha(parent / "checkpoint.json")))


def previous(folder, image):
    """Verify an independently restored parent before carrying its state forward."""
    pin = read_json(folder / "checkpoint.json")
    if pin["image"] != image or pin["source"] != files(folder / "work"):
        raise ValueError("Changed native image or parent source")
    return pin


def reserve(parent, output, image):
    """Apply single-provider admission and preserve the real post-recovery ledger with both stores."""
    prior = previous(parent, image)
    work = output / "work"
    shutil.copytree(parent / "work", work)
    edit(work, "partner.patch")
    shutil.copyfile(HERE / "partner.ts", work / "src/partner.ts")
    book = output / "provider-ledger.json"
    with v1.compiled_host(work) as (host, build):
        build_tests(host, build)
        database, search = stores(host, parent, prior, output)
        with database, search, v1.vendor(host, output=book) as node:
            result = v1.exercise(host, node, concurrent=True)
            with launch(host):
                moves.equal("inherited-reviews", prior["moves"]["items"], v1.reviews(host))
    pin = dict(manifest(work, output), image=image, providerSha256=sha(book),
               reservedOrderId=result["orderId"], priorPartner=result, parent=sha(parent / "checkpoint.json"))
    p1.verify_reservation(output, pin, result)
    dump(output / "checkpoint.json", pin)



CONTROLS = {
    "reroute": ('provider = "North"', 'provider = "South"', "inherited/unexpected-attempt/South"),
    "sticky": ("const provider = assignment();", 'const provider = "North";', "first-new/wrong-provider"),
}


def route(parent, output, image):
    """Kill v1 with a committed second reservation, then upgrade a copy without modifying its events."""
    previous(parent, image)
    output.mkdir(parents=True)
    pin = p1.prepare(parent / "work", parent, output)
    dump(output / "pin.json", pin)
    work = output / "reference"
    shutil.copytree(parent / "work", work)
    edit(work, "routing.patch")
    shutil.copyfile(HERE / "partner.test.js", work / "tests/partner.test.js")
    # The common harness executes this migration twice. Optional event decoding needs no DDL.
    (work / "routing.sql").write_text("-- The v1 event and snapshot remain readable.\n")
    with v1.compiled_host(work) as (host, build):
        build_tests(host, build)
    panel(parent, output, image)


def panel(parent, output, image):
    """Restore identical persisted inputs for each reference and behavioral control."""
    previous(parent, image)
    pin = read_json(output / "pin.json")
    for name in ("reference", *CONTROLS):
        work = output / name
        if name in CONTROLS:
            shutil.copytree(output / "reference", work)
            before, after, expected = CONTROLS[name]
            p1.replace(work / "src/partner.ts", before, after)
        try:
            result = p1.grade(work, parent, output, pin)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            dump(output / (name + ".json"), dict(kind="setup", error=type(error).__name__))
            raise
        dump(output / (name + ".json"), result)
        print(name, result["kind"], result.get("assertion", ""), flush=True)
        if name == "reference":
            if result["kind"] != "passed":
                raise RuntimeError(f"Failed reference: {result}")
        elif result["kind"] != "behavioral" or result["assertion"] != expected:
            raise RuntimeError(f"Missed control {name}: {result}")


def fuzz(output, image):
    """Run the original 64 HTTP commands on a separate restore before the v1 ledger was populated."""
    previous(output / "reviews", image)
    previous(output / "single", image)
    with (patch.object(wire, "compiled_host", v1.compiled_host), patch.object(wire, "serve", launch)):
        observations = wire.run(output / "single/work", output / "reviews", 112)
    dump(output / "wire.json", observations)


def results(parent, output, image):
    """Retain the restored input identities, source hashes and observed results without live databases."""
    reviews = previous(output / "reviews", image)
    single = previous(output / "single", image)
    routed = output / "routing"
    inputs = ("reviews.ts", "reviews.patch", "partner.ts", "partner.patch", "routing.patch",
              "partner.test.js", "qualify_alchemy.py", "../task.md", "../observed_provider.py",
              "../south.py", "../qualify_routing.py", "../../partner-reservation/verify_partner.py",
              "../../partner-reservation/fuzz_partner.py",
              "../../reassignment/verify_moves.py", "../../reassignment/repairs/reviews.sql")
    cases = {name: read_json(routed / (name + ".json")) for name in ("reference", *CONTROLS)}
    reservation = single["priorPartner"]
    return dict(
        arm="alchemy-native", image=image, parentImage=read_json(parent / "checkpoint.json")["image"],
        parent=reviews["parent"], source=SOURCE, lock=single["source"]["package-lock.json"],
        wire=read_json(output / "wire.json"), moves=reviews["moves"], reviewsCheckpoint=single["parent"],
        single={name: reservation[name] for name in ("kind", "providerReservations", "revision",
                                                     "retainedReviews", "restarts")},
        handoff=read_json(routed / "pin.json"), cases=cases,
        inputs={name: sha(HERE / name) for name in inputs},
        application=files(routed / "reference"))


def qualify(parent, output, image):
    """Carry one native application through all three stages, aborting on any unqualified parent."""
    output.mkdir(parents=True)
    with native(image):
        reassign(parent, output / "reviews", image)
        print("reassignment passed", flush=True)
        reserve(output / "reviews", output / "single", image)
        print("single provider passed", flush=True)
        route(output / "single", output / "routing", image)
        fuzz(output, image)
    dump(output / "results.json", results(parent, output, image))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("image", help="Digest of the offline native Node image")
    args = parser.parse_args()
    qualify(args.parent.resolve(), args.output.resolve(), args.image)
