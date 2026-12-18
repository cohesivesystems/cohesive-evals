"""Reconstruct both post-session approval applications in a new directory without modifying author evidence."""
import argparse
from pathlib import Path
import shutil

from author_database import POSTGRES_ENV, carried_database
from author_session import tool_digest
from grade_release import DLL, command, compiled_host
from cohesive_evals.evidence import read_json
from sdk_release import upgrade
from warehouse_replay import apply

HERE = Path(__file__).resolve().parent
OVERLAY = HERE / "replay"
COMPACT = HERE / "participant-grants/compact"
ARMS = ("cohesive", "cohesive-mcp")
REPLAYS = {
    "service": (HERE / "results", OVERLAY),
    "delivery": (COMPACT, COMPACT / "replay"),
    "timing": (COMPACT / "guard-trial", COMPACT / "guard-trial/timing"),
}


def compose_service(work, arm):
    """Apply the original #292 service replay to the two different store layouts."""
    app = work / "src" / "Fulfillment.Application"
    # CLI defined the store in its endpoint file. MCP used a second file.
    (app / "PartnerRecoveryEndpoints.cs").unlink()
    if arm == "cohesive-mcp":
        (app / "PartnerRecoveryStore.cs").unlink()
    shutil.copyfile(OVERLAY / "PartnerRecovery.cs", app / "PartnerRecovery.cs")
    apply(work, OVERLAY / "service.patch")
    apply(work, OVERLAY / f"{arm}.patch")


def check_registration(source, archive, destination, patch, expected):
    """Require a successful build and the specific startup rejection on a private database copy."""
    shutil.copytree(source, destination)
    apply(destination, patch)
    expect_rejection(destination, archive, expected, patch.name)


def expect_rejection(work, archive, expected, label):
    """A build failure or unrelated migration error cannot satisfy a registration control."""
    if tool_digest(work) != expected["tree"]:
        raise ValueError(f"Registration control differs from its pin: {label}")
    seed = read_json(archive / "checkpoint.json")
    with compiled_host(work, environment=POSTGRES_ENV, image=seed["authorImage"]) as (host, build):
        build.check_returncode()
        with carried_database(host, archive / "database.dump", seed["databaseSha256"]):
            result = command(host, "dotnet", DLL, "--migrate-only", check=False)
            if not result.returncode or expected["cause"] not in result.stdout + result.stderr:
                raise RuntimeError(f"Missing expected registration rejection for {label}")
            print(f"{label}: rejected during registration as expected")


def prepare(root, feed, destination, *, replay="service"):
    """Verify the selected frozen trees, relock copies offline and check the exact replay outputs."""
    evidence, overlay = REPLAYS[replay]
    pins = read_json(overlay / "sdk.json")
    destination.mkdir(parents=True)
    for arm in ARMS:
        source = root / "submitted" / arm
        original = read_json(evidence / arm / "public.json")
        if tool_digest(source) != original["submittedTree"]:
            raise ValueError(f"{arm} must start at the frozen approval submission")
        work = destination / "submitted" / arm
        shutil.copytree(source, work)
        upgrade(work, feed, pins["previous"], pins["manifest"], pins["tools"], include_tests=True)
        if replay == "service":
            compose_service(work, arm)
        elif replay == "timing":
            # Check the original explicit settings before removing either override.
            expected = read_json(overlay / "controls.json")[arm]
            expect_rejection(work, root / "stage/evidence" / arm, expected, arm)
            apply(work, overlay / f"{arm}.patch")
        elif arm == "cohesive-mcp":
            # The CLI author used a custom worker. Keep that application unchanged.
            apply(work, overlay / "predicate.patch")
            apply(work, overlay / "parking.patch")
        if tool_digest(work) != pins["trees"][arm]:
            raise ValueError(f"{arm} replay differs from the qualified tree")
        shutil.copytree(root / "stage/evidence" / arm, destination / "stage/evidence" / arm)

    if replay == "delivery":
        controls = read_json(overlay / "controls.json")
        archive = root / "stage/evidence/cohesive-mcp"
        check_registration(root / "submitted/cohesive-mcp", archive, destination / "original-guard",
                           overlay / "predicate.patch", controls["original-guard"])
        check_registration(destination / "submitted/cohesive-mcp", archive, destination / "clear-recovery-key",
                           overlay / "clear-key.patch", controls["clear-recovery-key"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("feed", type=Path)
    parser.add_argument("destination", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--delivery", dest="replay", action="store_const", const="delivery",
                       help="Replay #307 with the original guard and check both startup rejections")
    modes.add_argument("--timing", dest="replay", action="store_const", const="timing",
                       help="Replay #315 with the submitted request timeout and SDK-derived leases")
    parser.set_defaults(replay="service")
    args = parser.parse_args()
    prepare(args.root.resolve(), args.feed.resolve(), args.destination.resolve(), replay=args.replay)
