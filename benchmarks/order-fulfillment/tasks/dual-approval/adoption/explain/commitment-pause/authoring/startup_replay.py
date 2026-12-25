"""Recheck #388 startup on isolated copies, outside the frozen author grades."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import secrets
import shutil
import subprocess
import time

from author_database import CONNECTION
from cohesive_evals.evidence import dump, read_json, sha
from defaults_trial import DATA as ORIGINAL
from registration_results import other_warehouse
from sdk_release import relock
from stage_sdk import change_sdk
from verify_expiry import WrongObservation
from verify_pause import (
    CHECKPOINT, CONTROL, DONE, LOCAL, MEMBER, access, checked, equal, grade,
    migrate, panel, serve, sql, tool_digest,
)
from warehouse_replay import apply
from warehouse_search import request

DATA = ORIGINAL.parent / "independent-reads"
SLOTS = ("1-source", "1-cli")


def frozen(slot):
    """Return the archived tree hash, including generated exports and lockfiles."""
    return next(row["tree"] for row in read_json(ORIGINAL / "results.json") if row["slot"] == slot)


def stage(original, feed, folder, slot):
    """Check a sealed application before applying only its replay patch and SDK pin."""
    if tool_digest(original) != frozen(slot):
        raise ValueError(f"Unexpected #388 tree for {slot}")
    sdk = read_json(DATA / "sdk.json")
    app = folder / "app"
    shutil.copytree(original, app)
    apply(app, DATA / f"{slot}.patch")
    change_sdk(app, feed, sdk)
    project = app / "Development/Fulfillment.Development.csproj"
    project.write_text(project.read_text().replace(sdk["previous"], sdk["revision"][:8]))
    relock(app, "Development")
    shutil.copyfile(feed / "dependency-manifest.json", app / "dependency-manifest.json")


def independent_reads(client, pages):
    """Compare exact HTTP data with the restored publication while Orders cannot respond."""
    read = client.request
    equal("publication", (200, {"state": "Active"}), read("anonymous", "/warehouse-publications"))
    for site, items in pages.items():
        equal(f"page.{site}", (200, items), read("anonymous", f"/locations/{site}/pick-list"))
    equal("unready.pause", (503, None), read("reviewer", CONTROL + "pause", {}))


def reconnect(host, db, client, pages):
    """Suspend only this isolated fixture, then demand recovery without restarting the app."""
    sql(db, f"UPDATE {MEMBER} SET capabilities=ARRAY['fulfillment.control'] WHERE {LOCAL} AND actor='reviewer'")
    with ExitStack() as running:
        subprocess.run(["docker", "pause", db], stdout=subprocess.DEVNULL, check=True)
        try:
            running.enter_context(serve(host))
            independent_reads(client, pages)
        finally:
            subprocess.run(["docker", "unpause", db], stdout=subprocess.DEVNULL, check=True)
        deadline = time.monotonic() + 25
        while True:
            reply = client.request("reviewer", CONTROL + "pause", {})
            if reply != (503, None) or time.monotonic() >= deadline:
                break
            time.sleep(0.2)
        equal("recovered.pause", DONE, reply)
        equal("recovered.resume", DONE, client.request("reviewer", CONTROL + "resume", {}))
        equal("recovered.permission", (403, None), client.request("operator", CONTROL + "pause", {}))


def probe(app, archive):
    """Observe refusal and stalled connections separately, retaining build and setup errors."""
    checked(archive / "checkpoint.json", CHECKPOINT)
    seed = read_json(archive / "checkpoint.json")
    keys = {role: secrets.token_hex(24) for role in access.ROLES}
    env = {f"FixtureKeys__{name}": value for name, value in keys.items()}
    # Bound the three sequential startup attempts in the existing readiness window.
    env["ConnectionStrings__Orders"] = CONNECTION + ";Timeout=1;Command Timeout=2"
    with access.compiled_host(app, environment=env, image=seed["authorImage"]) as (host, build):
        if build.returncode:
            return dict(kind="build", exit=build.returncode)
        client = access.Client(host, keys)
        with access.warehouse_search(host, archive=archive / "search.tar.gz", digest=seed["searchSha256"]):
            pages = {site: request(host, "/warehouse-pick-pages/_doc/" + site)[1]["_source"]["items"]
                     for site in ("A", "B", "H")}
            if not any(pages.values()):
                raise ValueError("The archive needs at least one populated page")
            pages["absent-location"] = []
            with serve(host):
                independent_reads(client, pages)
            with access.carried_database(host, archive / "database.dump", seed["databaseSha256"]) as db:
                migrate(host)
                reconnect(host, db, client, pages)
    return dict(kind="passed", pageSizes={k: len(v) for k, v in pages.items()},
                refused=True, stalled=True, pending=503, recovered=[204, 204, 403])


def check_restart(app, archive):
    """Preserve the first named behavioral failure separately from fixture failures."""
    try:
        return probe(app, archive)
    except WrongObservation as error:
        return error.result
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        return dict(kind="setup", detail=type(error).__name__)


def report(root, slot, previous):
    """Require every independent result and tie it to the reviewed replay and frozen input."""
    folder = root / slot
    checks = {path.stem: read_json(path) for path in (folder / "checks").glob("*.json")}
    missing = set(panel(previous)) - checks.keys()
    # A failed build or setup can stop grade() early. Keep the actual first failure.
    if missing and not any(row["kind"] in ("setup", "build") for row in checks.values()):
        raise ValueError(f"Incomplete grade for {slot}: {sorted(missing)}")
    return {
        "original": frozen(slot),
        "patch": sha(DATA / f"{slot}.patch"),
        "tree": tool_digest(folder / "app"),
        "checks": {name: checks[name] for name in panel(previous) if name in checks},
        "notRun": sorted(missing),
        "secondWarehouse": read_json(folder / "other/control.scope.json"),
        "startup": read_json(folder / "restart.json"),
    }


def main():
    """Stage clean copies and run the existing panel, second warehouse and separate startup probe."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("candidates", "feed", "archive", "previous", "output"):
        parser.add_argument(name, type=lambda value: Path(value).resolve())
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    checked(args.archive / "checkpoint.json", CHECKPOINT)
    results = {}
    for slot in SLOTS:
        folder = args.output / slot
        app = folder / "app"
        stage(args.candidates / slot, args.feed, folder, slot)
        grade(app, args.archive, args.previous, folder / "checks", [])
        other_warehouse(app, args.archive, args.previous, folder / "other", recheck_first=True)
        dump(folder / "restart.json", check_restart(app, args.archive))
        results[slot] = report(args.output, slot, args.previous)
        dump(args.output / "results.json", results)
    for row in results.values():
        observations = [*row["checks"].values(), row["secondWarehouse"], row["startup"]]
        if any(item["kind"] != "passed" for item in observations):
            raise SystemExit("One or more replay checks failed. Inspect results.json.")


if __name__ == "__main__":
    main()
