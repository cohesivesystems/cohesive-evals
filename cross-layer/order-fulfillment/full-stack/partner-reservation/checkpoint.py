"""Advance three independently restored warehouses through reassignment and preserve their review histories."""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reassignment"))
from verify_moves import app, carried_database, compiled_host, equal, exercise, request, reviews, serve, sql, warehouse_search, wanted
from participant import files
from cutover_pages import expected


def sha(path):
    """Digest the complete archive before exposing it to a participant."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(work, arm, output, integrations):
    """Restore actual previous archives and validate the cold service after snapshotting both stores again."""
    previous = HERE.parent / "reassignment/evidence" / arm / "session"
    checkpoint = json.loads((previous / "checkpoint.json").read_text())
    output.mkdir(parents=True, exist_ok=False)
    source = output / "work"
    shutil.copytree(work, source, ignore=shutil.ignore_patterns("bin", "obj", ".git"))
    if arm != "conventional":
        if not integrations or sha(integrations) != "28254354c4d3041588c026e2efaa1cbc6e2bec313a9f6f54feb11749812538f4":
            raise ValueError("Supply the pinned Integrations SDK package")
        shutil.copyfile(integrations, source / "packages" / integrations.name)
    pg, es = output / "database.dump", output / "search.tar.gz"
    with compiled_host(source) as (host, build):
        build.check_returncode()
        with carried_database(host, previous / pg.name, checkpoint["databaseSha256"], pg) as db, warehouse_search(
                host, archive=previous / es.name, digest=checkpoint["searchSha256"], final_dump=es):
            sql(db, (source / "review.sql").read_text())
            facts = exercise(host, db)
            docs = {site: request(host, "/warehouse-pick-pages/_doc/" + site)[1] for site in ("A", "B", "H")}
        with carried_database(host, pg, sha(pg)), warehouse_search(host, archive=es, digest=sha(es)), serve(host):
            equal("retained-reviews", facts["items"], reviews(host))
            for site, doc in docs.items():
                restored = request(host, "/warehouse-pick-pages/_doc/" + site)[1]
                equal("restored-document-" + site, (doc["_source"], doc["_version"]), (restored["_source"], restored["_version"]))
                equal("retained-page-" + site, (200, expected("H") if site == "H" else wanted(site, True)), app(host, "/locations/" + site + "/pick-list"))
    evidence = dict(arm=arm, databaseSha256=sha(pg), searchSha256=sha(es), source=files(source),
                    priorReassignment=facts, priorDatabaseSha256=checkpoint["databaseSha256"],
                    priorSearchSha256=checkpoint["searchSha256"], versions={k:v["_version"] for k,v in docs.items()})
    (output / "checkpoint.json").write_text(json.dumps(evidence, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("arm", choices=("conventional", "cohesive", "cohesive-mcp"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--integrations", type=Path)
    args = parser.parse_args()
    prepare(args.work.resolve(), args.arm, args.output.resolve(), args.integrations)
