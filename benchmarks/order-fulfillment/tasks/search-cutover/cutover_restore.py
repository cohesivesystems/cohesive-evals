"""Separate exact two-store restoration from the public search cutover contract."""

from cohesive_evals.evidence import sha
from verify import (
    DOTNET, WrongObservation, app, carried_database, check_page, equal, expected,
    request, serve, warehouse_search,
)

SITES = ("A", "B", "H")


def pages(host):
    """Check the final public documents and retain their complete sources and storage versions."""
    result = {}
    for site in SITES:
        status, document = request(host, "/warehouse-pick-pages/_doc/" + site)
        source = document.get("_source") if isinstance(document, dict) else None
        if status != 200 or not isinstance(source, dict):
            raise WrongObservation("stored-" + site, "published page", (status, source))
        equal("stored-" + site, (site, expected(site, moved=True)),
              (source.get("location"), source.get("items")))
        if type(document.get("_version")) is not int:
            raise RuntimeError(f"Elasticsearch returned no integer version for {site}")
        result[site] = {"version": document["_version"], "source": source}
    return result


def verify_restart(host, captured, *, runtime=DOTNET):
    """Check the archive before launch, then grade the restarted app on observable D5 behavior."""
    # A broken restore is a fixture failure. Starting the app first can conceal it
    # or charge an otherwise correct publisher for rewriting an unchanged page.
    try:
        restored = pages(host)
    except WrongObservation as error:
        raise RuntimeError("Invalid warehouse pages before application startup") from error
    if restored != captured:
        raise RuntimeError("Warehouse restore changed the captured sources or versions before startup")

    with serve(host, runtime=runtime):
        equal("restore-active", (200, {"state": "Active"}), app(host, "/warehouse-publications"))
        for site in (*SITES, "unknown"):
            check_page(host, site, expected(site, moved=True))
        current = pages(host)
    return {
        "restoredVersions": {site: restored[site]["version"] for site in SITES},
        "restartVersions": {site: current[site]["version"] for site in SITES},
    }


def restore_cutover(host, database, search, captured, *, runtime=DOTNET):
    """Restore both dumps on a clean host and return pre-launch and live version observations."""
    with carried_database(host, database, sha(database)), warehouse_search(
        host, archive=search, digest=sha(search)
    ):
        return verify_restart(host, captured, runtime=runtime)
