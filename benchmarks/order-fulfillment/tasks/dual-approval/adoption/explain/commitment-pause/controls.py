"""Qualify the private pause grader with six single-fault builds from the clean approval application."""
import argparse
from pathlib import Path
import shutil
from typing import NamedTuple

from cohesive_evals.evidence import read_json
from verify_pause import CLEAN, HERE, PROJECT, grade, tool_digest
from warehouse_replay import apply


class Defect(NamedTuple):
    """A fault must reach the intended business assertion on its own fresh database."""

    case: str
    assertion: str
    edits: tuple[tuple[str, str, str], ...]


DEFECTS = {
    "skip-replacement": Defect("pause.expire", "expiry.paused", ((
        "PartnerReservationEndpoints.cs",
        '            var policy = await process.PointRead(domain.Commitments, "inventory");\n'
        '            if (policy.Entity == null || policy.Entity.Paused == true)\n'
        '                return PartnerAdmission.Conflict;\n', ""),)),
    "block-proposal": Defect("pause.approve", "proposal.create", ((
        "PartnerRecovery.cs", "        await process.Transition(domain.ProposePartnerRecovery,",
        '        var policy = await process.PointRead(domain.Commitments, "inventory");\n'
        '        if (policy.Entity == null || policy.Entity.Paused == true)\n'
        '            return PartnerAdmission.Conflict;\n'
        '        await process.Transition(domain.ProposePartnerRecovery,'),)),
    "persist-approver": Defect("pause.approve", "approval.unchanged", (
        ("PartnerRecovery.cs", "SupervisorDecision(input.Actor, policy.Entity.Paused == true)",
         "SupervisorDecision(input.Actor, false)"),
        ("PartnerRecovery.cs", "if (accepted == false)", "if (accepted == false || policy.Entity.Paused == true)"))),
    "stop-delivery": Defect("pause.drain.reserve", "reserve.receipt", (
        ("Program.cs", "new PartnerJsonContentHandler())\n    .AddAsKeyed(ServiceLifetime.Singleton);\n"
         "builder.Services.AddKeyedSingleton(PartnerDelivery.ClientName",
         "new PartnerJsonContentHandler(database, site))\n    .AddAsKeyed(ServiceLifetime.Singleton);\n"
         "builder.Services.AddKeyedSingleton(PartnerDelivery.ClientName"),
        ("PartnerJsonContentHandler.cs", "class PartnerJsonContentHandler :",
         "class PartnerJsonContentHandler(Npgsql.NpgsqlDataSource? database = null, string? site = null) :"),
        ("PartnerJsonContentHandler.cs", "        if (request.Content", """        if (database != null)
        {
            await using var cmd = database.CreateCommand("SELECT paused FROM partner_commitments WHERE partition_key=$1");
            cmd.Parameters.AddWithValue(site!);
            if (await cmd.ExecuteScalarAsync(ct) is true)
                return new HttpResponseMessage(System.Net.HttpStatusCode.ServiceUnavailable);
        }
        if (request.Content"""))),
    "revoked-approval": Defect("pause.replay", "retry.revoked", ((
        "PartnerReservationEndpoints.cs", 'write: new("fulfillment.approve")',
        'write: new("fulfillment.read")'),)),
    "forget-on-restart": Defect("control.scope", "reserve.409", ((
        "Program.cs", "ON CONFLICT DO NOTHING",
        "ON CONFLICT (partition_key, id) DO UPDATE SET paused=false"),)),
}


def plant(project, defect):
    """Replace each exact anchor once, aborting on any drift before building."""
    for name, before, after in defect.edits:
        file = project / name
        source = file.read_text()
        if source.count(before) != 1:
            raise ValueError(f"Unexpected mutation site in {name}")
        file.write_text(source.replace(before, after))


def stage(previous, target, defect=None):
    """Reconstruct one application from the clean baseline, leaving the original read-only."""
    if tool_digest(previous) != CLEAN:
        raise ValueError("Wrong #334 baseline")
    shutil.copytree(previous, target)
    apply(target, HERE / "reference.patch")
    if defect:
        plant(target / PROJECT, defect)


def caught(result, defect):
    """Registration, infrastructure and unrelated failures cannot qualify a planted fault."""
    return result.get("kind") == "behavioral" and result.get("assertion") == defect.assertion


def qualify(args):
    """Run only the targeted scenario per control and preserve each classified observation."""
    failures = []
    for name in args.names or DEFECTS:
        defect = DEFECTS[name]
        root = args.root / name
        stage(args.previous, root / "app", defect)
        print(name, flush=True)
        grade(root / "app", args.archive, args.previous, root / "grades", [defect.case])
        if not caught(read_json(root / "grades" / (defect.case + ".json")), defect):
            failures.append(name)
    if failures:
        raise SystemExit(f"Unqualified controls: {failures}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("previous", "archive", "root"):
        parser.add_argument(field, type=lambda value: Path(value).resolve())
    parser.add_argument("names", nargs="*")
    qualify(parser.parse_args())
