"""Carry the three actual review effects and both warehouse stores forward into an empty organizational topic."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reassignment"))
from verify_moves import (app, carried_database, compiled_host, equal, exercise, request, reviews, serve,
                          sql, warehouse_search, wanted)
from participant import files

PACKAGES = {
    "Confluent.Kafka": "bbd55a73156988aaa52ea7182b5f5179a23ca90720dc6c44625898f5469f7783",
    "librdkafka.redist": "9ce6ba51ae7257e0dea5c246370c9626296653ce6071533606e8ad1b99a33b80",
}


def prepare(source, archive, output):
    """Run the parent behavior on the exact source, snapshot at quiescence and prove a cold restore."""
    facts = json.loads((archive / "checkpoint.json").read_text())
    work = output / "work"
    shutil.copytree(source, work, ignore=shutil.ignore_patterns("bin", "obj", ".git"))
    for name, digest in PACKAGES.items():
        package = Path.home() / ".nuget/packages" / name.lower() / "2.8.0" / (name.lower() + ".2.8.0.nupkg")
        if hashlib.sha256(package.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Broker SDK archive digest mismatch for {name}")
        shutil.copyfile(package, work / "packages" / (name + ".2.8.0.nupkg"))
    pg, es = output / "database.dump", output / "search.tar.gz"
    with compiled_host(work) as (host, build):
        build.check_returncode()
        with carried_database(host, archive/"database.dump", facts["databaseSha256"], pg) as db, warehouse_search(
                host, archive=archive/"search.tar.gz", digest=facts["searchSha256"], final_dump=es):
            sql(db, (work/"review.sql").read_text())
            result = exercise(host, db)
        pg_hash = hashlib.sha256(pg.read_bytes()).hexdigest()
        es_hash = hashlib.sha256(es.read_bytes()).hexdigest()
        with carried_database(host, pg, pg_hash), warehouse_search(host, archive=es, digest=es_hash), serve(host):
            equal("retained-review-ids", result["items"], reviews(host))
            for location in ("A", "B"):
                equal("cold-page", (200, wanted(location, True)), app(host, "/locations/"+location+"/pick-list"))
            equal("cold-unrelated", result["unrelatedVersion"], request(host,"/warehouse-pick-pages/_doc/H")[1]["_version"])
    (output/"checkpoint.json").write_text(json.dumps(dict(arm=facts["arm"], brokerTopic="warehouse-reservations", source=files(work), databaseSha256=pg_hash,
        searchSha256=es_hash, previousDatabase=facts["databaseSha256"], previousSearch=facts["searchSha256"],
        reviews=result["items"], unrelatedVersion=result["unrelatedVersion"]),indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "archive", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    prepare(args.source.resolve(), args.archive.resolve(), args.output.resolve())
