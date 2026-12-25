"""Preserve the qualified order, original external reservation and warehouse data for the payment fork."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent / "partner-reservation"))
from verify_partner import app, carried_database, compiled_host, equal, exercise, ledger, request, reviews, serve, sql, vendor, warehouse_search
from participant import files


def digest(path):
    """Hash an exported ledger or store archive before its independent restore."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def prepare(work, arm, output):
    """Run the previous real crash scenario, snapshot all three stores and verify the retained external identity."""
    previous = HERE.parent / "partner-reservation/evidence" / arm / "session"
    old = json.loads((previous / "checkpoint.json").read_text())
    output.mkdir(exist_ok=False,parents=True)
    source = output / "work"
    shutil.copytree(work,source,ignore=shutil.ignore_patterns("bin","obj",".git"))
    pg, es, book = (output / n for n in ("database.dump","search.tar.gz","provider-ledger.json"))
    with compiled_host(source) as (host,build):
        build.check_returncode()
        with carried_database(host,previous / pg.name,old["databaseSha256"],pg) as db, warehouse_search(
                host,archive=previous / es.name,digest=old["searchSha256"],final_dump=es), vendor(
                    host,book,initial=previous / book.name) as node:
            if (source / "partner.sql").exists():
                sql(db,(source / "partner.sql").read_text())
            observed = exercise(host,node)
            docs = {k: request(host,"/warehouse-pick-pages/_doc/"+k)[1] for k in ("A","B","H")}
            with serve(host):
                items = reviews(host)
        with carried_database(host,pg,digest(pg)), warehouse_search(host,archive=es,digest=digest(es)), vendor(host,initial=book) as node, serve(host):
            record, = ledger(node)
            equal("retained-provider-reference",observed["reference"],record[4])
            equal("retained-order", (200,dict(state="Reserved",reference=record[4],revision=1)),
                  app(host,"/orders/"+record[1]+"/partner-reservation"))
            equal("retained-reviews",items,reviews(host))
            for site,doc in docs.items():
                after=request(host,"/warehouse-pick-pages/_doc/"+site)[1]
                equal("retained-search-"+site,(doc["_source"],doc["_version"]),(after["_source"],after["_version"]))
    manifest = dict(arm=arm,source=files(source),databaseSha256=digest(pg),searchSha256=digest(es),
                    providerSha256=digest(book),reservedOrderId=observed["orderId"],priorPartner=observed)
    (output / "checkpoint.json").write_text(json.dumps(manifest,indent=2)+"\n")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm",choices=("conventional","cohesive","cohesive-mcp"))
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    prepare(args.work.resolve(),args.arm,args.output.resolve())
