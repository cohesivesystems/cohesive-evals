"""Qualify pending publication across a two-store restore of a completed cutover reference."""

from pathlib import Path
import sys

# The page fixture prepends tasks/ and historical/, both containing another verify.py.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cohesive_evals.evidence import sha
from verify import (
    WrongObservation, app, carried_database, check_page, converge, equal, expected,
    request, serve, sql, warehouse_search,
)
from rollback import scalar


def source_state(db):
    """Read the independent stock fact and, where present, the reference's pending marker."""
    units = scalar(db, "SELECT units FROM picking_stock WHERE location='B' AND sku='x'")
    state = {"units": units}
    if scalar(db, "SELECT to_regclass('public.pick_dirty') IS NOT NULL") == "t":
        state["dirtyB"] = scalar(db, "SELECT count(*) FROM pick_dirty WHERE location='B'")
    return state


def observe_index(host, items):
    """Check B directly against the oracle and return its stored version, before any HTTP fallback."""
    status, document = request(host, "/warehouse-pick-pages/_doc/B")
    equal("stored-B-status", 200, status)
    payload = document.get("_source") if isinstance(document, dict) else None
    if not isinstance(payload, dict) or "_version" not in document:
        raise WrongObservation("stored-B-document", "versioned source", document)
    equal("stored-B", ("B", items), (payload.get("location"), payload.get("items")))
    return document["_version"]


def exercise(host, runtime, database, database_digest, search, search_digest, pending):
    """Stage an offline write on a disposable restore, then recover from its dump and an older index.

    Call on an idle compiled host with the final moved P016 fixture. Preserve the
    original stores. Propagate setup errors separately from named mismatches.
    """
    if pending.exists():
        raise FileExistsError(pending)
    old = expected("B", moved=True)
    new = expected("B", moved=True, short=True)
    if old == new:
        raise ValueError("The offline write must invalidate the stored page")
    with carried_database(host, database, database_digest, pending) as db:
        before = source_state(db)
        equal("before-offline-write", "2", before["units"])
        if "dirtyB" in before:
            equal("initially-drained", "0", before["dirtyB"])
        sql(db, "UPDATE picking_stock SET units=1 WHERE location='B' AND sku='x'")
        queued = source_state(db)
        equal("offline-write", "1", queued["units"])
        if "dirtyB" in queued:
            equal("pending-marker", "1", queued["dirtyB"])

    digest = sha(pending)
    with carried_database(host, pending, digest) as db, warehouse_search(
        host, archive=search, digest=search_digest
    ):
        equal("pending-source-restore", queued, source_state(db))
        version = observe_index(host, old)
        with serve(host, runtime=runtime):
            elapsed = converge(host, "B", new, old)
            equal("active-after-recovery", (200, {"state": "Active"}), app(host, "/warehouse-publications"))
            for site in ("A", "H"):
                check_page(host, site, expected(site, moved=True))
        recovered = observe_index(host, new)
        after = source_state(db)
        equal("stock-after-recovery", "1", after["units"])
        if "dirtyB" in after:
            equal("drained-marker", "0", after["dirtyB"])
    return dict(kind="passed", database=database_digest, search=search_digest, pending=digest,
                before=before, queued=queued, after=after, oldVersion=version,
                recoveredVersion=recovered, convergenceSeconds=elapsed)
