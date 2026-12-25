"""Grade a frozen warehouse application on a clean restore and carry only the independently verified state."""

import argparse
from contextlib import ExitStack
from enum import StrEnum
import json
from pathlib import Path
import subprocess
import sys

from author_database import POSTGRES_ENV, carried_database
from grade_release import DLL, PROJECT, command, compiled_host, serve
from warehouse_search import warehouse_search
from reservation_partner import ledger, vendor
from sdk_release import checked
from cohesive_evals.evidence import read_json, sha

ROOT = Path(__file__).resolve().parent.parent
STAGES = ("historical", "search-cutover", "reassignment")
INTEGRATIONS = ("partner-reservation", "payment")


class SettlementMode(StrEnum):
    """One crash schedule. Both upgrade schedules include a third crash during pending retries."""

    STANDARD = "two-crash"
    PENDING = "pending"
    CAPTURE = "upgrade-capture"
    REFUND = "upgrade-refund"

    @property
    def pending(self):
        """Whether staff retry during a lost refund reply."""
        return self is not SettlementMode.STANDARD

    @property
    def upgrade_after(self):
        """Return the committed operation before replacement, or None for a single build."""
        return {self.CAPTURE: "capture", self.REFUND: "refund"}.get(self)


REPLACEMENT = Path("replacement") / PROJECT


def install_replacement(host, migration):
    """Install the staged build while stopped, then run its declared, repeatable migration."""
    command(host, "mv", f"{PROJECT}/bin", "original-bin")
    command(host, "mv", str(REPLACEMENT / "bin"), f"{PROJECT}/bin")
    if migration:
        command(host, "dotnet", DLL, *migration)


def payment_upgrade(exercise, args, host, inventory, processor, order):
    """Require one stopped-host switch after a provider commit. Keep the original payment assertions."""
    switched = False

    def replace():
        """Install the new binary and migrate while the processor reply remains unavailable."""
        nonlocal switched
        if switched:
            raise RuntimeError("Payment replacement already installed")
        install_replacement(host, args.migration_arg)
        switched = True

    result = exercise(host, inventory, processor, order, replace=replace)
    if not switched:
        raise RuntimeError("Payment schedule did not install its replacement")
    return dict(result, replacementAfter="decline" if args.decline_fault else "approval")


def settlement_check(exercise, args, host, inventory, processor, observer):
    """Record private processor attempts independently of deduplicated effects, including failed runs."""
    samples = {}

    def sample(label):
        """Count calls without retaining provider keys or receipt values."""
        calls = ledger(processor, attempts=True)
        samples[label] = {f"{method} {op}": calls.count([method, op])
                          for method in ("GET", "POST") for op in ("captures", "refunds")}

    def replace():
        """Measure attempts on the old build before migrating the same stores."""
        sample("beforeUpgrade")
        install_replacement(host, args.migration_arg)

    try:
        if args.fuzz:
            return exercise(host, inventory, processor)
        return exercise(host, inventory, processor, mode=args.settlement_mode, replace=replace)
    finally:
        # Instrument the stopped replacement separately from the independent HTTP grade.
        if observer and "beforeUpgrade" in samples:
            approved, _ = ledger(processor, payment=True)
            samples["delivery"] = observer(host, approved[1])
        sample("total")
        samples["committed"] = len(ledger(processor, movements=True))
        args.output.with_suffix(".attempts.json").write_text(json.dumps(samples, indent=2) + "\n")


def scenario(stage, commit_fault, fuzz, decline_fault):
    """Load one existing oracle per process. The historical and search graders both use the module name verify."""
    sys.path.insert(0, str(ROOT / stage))
    if stage == "settlement":
        from verify_settlement import exercise, fuzz as replay
        return replay if fuzz else exercise
    if stage == "partner-reservation":
        if fuzz:
            from fuzz_partner import exercise
        else:
            from verify_partner import exercise
    elif stage == "payment":
        if decline_fault:
            from verify_payment import lost_decline as exercise
        elif fuzz:
            from fuzz_payment import exercise
        else:
            from verify_payment import exercise
    elif commit_fault:
        from commit_fault import exercise
    elif stage == "reassignment":
        from verify_moves import exercise
    else:
        from verify import exercise
    return exercise


def confirm_cutover(host, output, documents):
    """Cold-restore both new stores and check the public pages, versions and publication status before handoff."""
    sys.path.insert(0, str(ROOT / "reassignment"))
    from checkpoint import pages
    from verify import app, check_page, equal, expected

    pg = output / "database.dump"
    search = output / "search.tar.gz"
    with carried_database(host, pg, sha(pg)), warehouse_search(host, archive=search, digest=sha(search)), serve(host):
        equal("restore-documents-and-versions", documents, pages(host))
        for site in documents:
            check_page(host, site, expected(site, moved=True))
        equal("restore-active", (200, {"state": "Active"}), app(host, "/warehouse-publications"))


def verify_reservation(folder, seed, grade):
    """Reject a changed provider archive or substitution of the order carried into payment."""
    rows = read_json(checked(folder / "provider-ledger.json", seed["providerSha256"]))
    expected = [grade["orderId"], "partner-widget", 2, grade["reference"]]
    if (seed["reservedOrderId"] != grade["orderId"] or len(rows) != 1
            or not rows[0] or not rows[0][0] or rows[0][1:] != expected):
        raise ValueError("The inherited order and provider receipt do not match")


def verify_handoff(host, output, result, documents, items):
    """Require a cold restore to preserve the reservation, its provider, reviews and published pages."""
    from verify_partner import app, equal, request, reviews

    pg = output / "database.dump"
    es = output / "search.tar.gz"
    with (carried_database(host, pg, sha(pg)), warehouse_search(host, archive=es, digest=sha(es)),
          vendor(host, initial=output / "provider-ledger.json") as node, serve(host)):
        equal("retained-provider", [[result["orderId"], result["reference"]]],
              [[row[1], row[4]] for row in ledger(node)])
        equal("retained-order", (200, dict(state="Reserved", reference=result["reference"], revision=1)),
              app(host, "/orders/" + result["orderId"] + "/partner-reservation"))
        equal("retained-reviews", items, reviews(host))
        for site, before in documents.items():
            after = request(host, "/warehouse-pick-pages/_doc/" + site)[1]
            equal("restored-" + site, (before["_source"], before["_version"]), (after["_source"], after["_version"]))
            equal("restored-read-" + site, (200, before["_source"]["items"]), app(host, "/locations/" + site + "/pick-list"))


def grade(args, *, settlement_observer=None):
    """Apply the declared migration to the input fixture, never the author's private test database."""
    exercise = scenario(args.stage, args.commit_fault, args.fuzz, args.decline_fault)
    from qualify import sql

    seed = read_json(args.archive / "checkpoint.json")
    with compiled_host(args.work.resolve(), image=seed["authorImage"], environment=POSTGRES_ENV) as (host, build):
        if not build.returncode and (args.settlement_mode.upgrade_after or args.payment_upgrade):
            # The predecessor migrates and starts. Build the replacement before the first fault.
            build = command(host, "dotnet", "build", str(REPLACEMENT), "-m:1",
                            "-p:RestoreLockedMode=true", check=False)
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
        # The contexts only dump the stores on a normal exit. Keep failed grades out of later inputs.
        with ExitStack() as stack:
            pg = stack.enter_context(carried_database(
                host, args.archive / "database.dump", seed["databaseSha256"],
                args.carry / "database.dump" if args.carry else None))
            if args.stage == "search-cutover":
                stack.enter_context(warehouse_search(host, final_dump=args.carry / "search.tar.gz" if args.carry else None))
            elif args.stage == "reassignment" or args.stage in INTEGRATIONS + ("settlement",):
                stack.enter_context(warehouse_search(host, archive=args.archive / "search.tar.gz",
                                                    digest=seed["searchSha256"],
                                                    final_dump=args.carry / "search.tar.gz" if args.carry else None))
            for script in args.sql:
                sql(pg, (args.work / script).read_text())
            if args.migration_arg:
                command(host, "dotnet", DLL, *args.migration_arg)
            if args.stage == "partner-reservation":
                book = args.carry / "provider-ledger.json" if args.carry else None
                inventory = stack.enter_context(vendor(host, book))
                result = exercise(host, inventory, 112) if args.fuzz else exercise(host, inventory, concurrent=True)
                if args.carry:
                    from verify_partner import request, reviews

                    documents = {k: request(host, "/warehouse-pick-pages/_doc/" + k)[1] for k in ("A", "B", "H")}
                    with serve(host):
                        items = reviews(host)
            elif args.stage == "settlement":
                reservations = checked(args.archive / "provider-ledger.json", seed["providerSha256"])
                payments = checked(args.archive / "payment-ledger.json", seed["paymentSha256"])
                inventory = stack.enter_context(vendor(host, initial=reservations))
                processor = stack.enter_context(vendor(host, initial=payments, payment=True, settlement=True))
                result = settlement_check(exercise, args, host, inventory, processor, settlement_observer)
            elif args.stage == "payment":
                book = args.archive / "provider-ledger.json"
                verify_reservation(args.archive, seed, seed["priorPartner"])
                inventory = stack.enter_context(vendor(host, args.carry / "provider-ledger.json" if args.carry else None, initial=book))
                processor = stack.enter_context(vendor(host, args.carry / "payment-ledger.json" if args.carry else None, payment=True))
                if args.payment_upgrade:
                    result = payment_upgrade(exercise, args, host, inventory, processor, seed["reservedOrderId"])
                elif args.fuzz:
                    result = exercise(host, inventory, processor)
                else:
                    result = exercise(host, inventory, processor, seed["reservedOrderId"])
            else:
                result = exercise(host, pg)
            if args.stage == "search-cutover" and args.carry:
                sys.path.insert(0, str(ROOT / "reassignment"))
                from checkpoint import pages

                documents = pages(host)
        if args.stage == "partner-reservation" and args.carry:
            verify_handoff(host, args.carry, result, documents, items)
        if args.stage == "search-cutover" and args.carry:
            confirm_cutover(host, args.carry, documents)
            result["restoredVersions"] = {site: value["version"] for site, value in documents.items()}
        return result


def main(argv=None, *, settlement_observer=None):
    """Write a named behavioral failure independently of build, migration or environment failures."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=STAGES + INTEGRATIONS + ("settlement",))
    for name in ("work", "archive", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--carry", type=Path, help="New directory for the next stage's independently graded stores")
    parser.add_argument("--sql", action="append", default=[], help="Reviewed migration relative to the work tree")
    parser.add_argument("--migration-arg", action="append")
    parser.add_argument("--commit-fault", action="store_true", help="Supplementary import rollback and retry check")
    parser.add_argument("--fuzz", action="store_true", help="Separate deterministic provider workload")
    parser.add_argument("--payment-upgrade", action="store_true",
                        help="Install replacement/ after losing the payment approval or decline")
    parser.add_argument("--decline-fault", action="store_true", help="Lose a terminal decline on a fresh processor")
    parser.add_argument("--settlement-mode", type=SettlementMode, choices=list(SettlementMode),
                        help="Upgrade modes switch to replacement/ and include pending retries and a third crash")
    from cohesive_evals.oracles.protocol import grader_args, selected_backend

    args = grader_args(parser, argv)
    if args.settlement_mode and (args.stage != "settlement" or args.fuzz):
        parser.error("A settlement crash schedule requires a separate settlement restore")
    args.settlement_mode = args.settlement_mode or SettlementMode.STANDARD
    if args.payment_upgrade and (args.stage != "payment" or args.fuzz or args.carry):
        parser.error("Payment upgrade requires a separate lost-reply payment restore")
    if args.decline_fault and (args.stage != "payment" or args.fuzz):
        parser.error("Loss of a decline requires its own payment restore")
    if args.fuzz and (args.carry or args.stage not in INTEGRATIONS + ("settlement",)):
        parser.error("Wire fuzzing needs a separate integration restore")
    if args.carry and (args.stage in ("settlement", "reassignment") or args.decline_fault):
        parser.error("No handoff for this stage")
    if args.commit_fault and (args.stage != "historical" or args.carry):
        parser.error("The import fault check requires a separate restore and cannot produce a checkpoint")
    if args.carry:
        args.carry.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(ROOT / "ranked"))
    from qualify import WrongObservation

    try:
        with selected_backend(args.oracle):
            result = grade(args, settlement_observer=settlement_observer)
    except WrongObservation as error:
        result = error.result
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        result = dict(kind="setup", detail=str(error))
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
