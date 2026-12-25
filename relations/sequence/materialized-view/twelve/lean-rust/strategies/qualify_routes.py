"""Build and qualify two dependency policies against the frozen twelve-input scorer."""
import argparse
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE))
import build
import run
import release
import gate

SDK = "e7bfbc22f63e6180fca485541970585beb70a5a8"
POLICIES = {"indexed": ".indexed .reliableBothImages", "grouped": ".grouped"}


def observer(mode):
    """Recognize exactly the new SQL layouts while retaining the cursor and result assertions."""
    source = run.bridge()
    # Recovery observes effective requests for committed roots. Read grouped
    # tokens or follow the two fixture references through the pinned paths.
    start_members = source.index("                array(select root||'/'||lookup")
    stop_members = source.index("            from cohesive_paged_generations g", start_members)
    if mode == "indexed":
        members = """
                array(select distinct root||'/'||facility_id from cohesive_paged_documents
                      join stops on root=load_id where scope=g.id order by 1),
                array(select root||'/'||carrier_id from cohesive_paged_documents
                      join loads on root=loads.id where scope=g.id and carrier_id is not null order by 1)
"""
        guard = """g.source_lookups=array['carriers','customers','equipment','equipmentTypes',
                 'facilities','preferences','profiles'] and """
    else:
        members = ",\n".join(f"""                array(select root||'/'||(token::jsonb->>1)
                      from cohesive_paged_groups cross join lateral unnest(keys) as t(token)
                      where scope=g.id and token::jsonb->>0='{name}' order by 1)"""
                             for name in ("facilities", "carriers")) + "\n"
        guard = "cardinality(g.source_lookups)=0 and "
    suffix = source[stop_members:].replace("g where name=$1", "g where " + guard + "name=$1")
    # Keep verification queries on the same independent connection used
    # by the existing carrier witness. The scorer instruments candidate reads.
    setup = source[source.index("        await using var witness ="):source.index("        for (int i = 0; i < probe.Stops.Count; i++)")]
    command = source.rindex("        using var cmd = new NpgsqlCommand", 0, start_members)
    suffix = suffix.replace('""", db);', '""", witness);', 1)
    source = source[:command] + setup + source[command:start_members] + members + suffix
    start = source.index('                if (sql.StartsWith("SELECT DISTINCT d.root FROM unnest("))')
    stop = source.index('                    if (after !=', start)
    replacement = (HERE / "Routes.cs.inc").read_text()
    return source[:start] + replacement.replace("EXPECT_GROUPED", str(mode == "grouped").lower()) + source[stop:]


def prepare(repo, out):
    """Archive the pinned SDK once for both strategies and build the release worker."""
    with patch.object(build, "SDK", SDK), patch.object(run, "SDK", SDK):
        build.prepare(repo, out / "sdk")
        release.prepare(out / "sdk", out / "release")


def qualify(mode, out):
    """Vary only the placement expression and physical trace parser in the original gate."""
    target = out / mode
    model = target / "model"
    model.mkdir(parents=True)
    for name in ("Observe.cs.inc", "Supplement.cs.inc"):
        shutil.copy(BASE / name, model)
    source = (BASE / "Search.lean").read_text().rstrip()
    (model / "Search.lean").write_text(source + f" (dependencies := {POLICIES[mode]})\n")
    files = run.inputs()
    for path in (HERE / "qualify_routes.py", HERE / "Routes.cs.inc"):
        files[str(path.relative_to(BASE.parents[4]))] = sha(path)
    bridge = observer(mode)
    original = run.stage

    def stage(folder, sdk):
        """Compile the original model with this policy and observe this strategy's reverse SQL."""
        with patch.object(run, "HERE", model), patch.object(run, "bridge", return_value=bridge):
            return original(folder, sdk)

    debug = target / "debug"
    with (patch.object(run, "SDK", SDK), patch.object(run, "stage", stage),
          patch.object(gate, "stage", stage), patch.object(run, "inputs", return_value=files),
          patch.object(gate, "inputs", return_value=files), patch.object(gate, "HERE", debug)):
        run.qualify(out / "sdk", debug)
        control = read_json(BASE / "report.json")["conditions"]
        data = read_json(debug / "report.json")["conditions"]
        for key in ("cases", "pages", "supplement"):
            if data[key] != control[key]:
                raise ValueError(f"Changed {mode} evidence for {key}")
        gate.qualify(out / "sdk", out / "release", target / "checked")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["build", *POLICIES])
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.mode == "build":
        prepare(args.repo.resolve(), args.output.resolve())
    else:
        qualify(args.mode, args.output.resolve())
