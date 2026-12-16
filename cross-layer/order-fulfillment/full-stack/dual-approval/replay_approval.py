"""Reconstruct both post-session approval applications in a new directory without modifying author evidence."""
import argparse
from pathlib import Path
import shutil

from author_session import tool_digest
from cohesive_evals.evidence import read_json
from sdk_release import upgrade
from warehouse_replay import apply

HERE = Path(__file__).resolve().parent
OVERLAY = HERE / "replay"
ARMS = ("cohesive", "cohesive-mcp")


def prepare(root, feed, destination):
    """Verify each frozen tree, relock its SDK offline and apply the same recovery Process to both variants."""
    pins = read_json(OVERLAY / "sdk.json")
    destination.mkdir(parents=True)
    for arm in ARMS:
        source = root / "submitted" / arm
        original = read_json(HERE / "results" / arm / "public.json")
        if tool_digest(source) != original["submittedTree"]:
            raise ValueError(f"{arm} must start at the frozen approval submission")
        work = destination / "submitted" / arm
        shutil.copytree(source, work)
        upgrade(work, feed, pins["previous"], pins["manifest"], pins["tools"], include_tests=True)
        app = work / "src" / "Fulfillment.Application"
        # CLI defined the store in its endpoint file. MCP used a second file.
        (app / "PartnerRecoveryEndpoints.cs").unlink()
        if arm == "cohesive-mcp":
            (app / "PartnerRecoveryStore.cs").unlink()
        shutil.copyfile(OVERLAY / "PartnerRecovery.cs", app / "PartnerRecovery.cs")
        apply(work, OVERLAY / "service.patch")
        apply(work, OVERLAY / f"{arm}.patch")
        if tool_digest(work) != pins["trees"][arm]:
            raise ValueError(f"{arm} replay differs from the qualified tree")
        shutil.copytree(root / "stage/evidence" / arm, destination / "stage/evidence" / arm)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("feed", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    prepare(args.root.resolve(), args.feed.resolve(), args.destination.resolve())
