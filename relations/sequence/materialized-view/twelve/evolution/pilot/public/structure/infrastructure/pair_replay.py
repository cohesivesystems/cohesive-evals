"""Diagnose a bounded JSON existence lookup separately from the frozen observer."""
import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.runtime import capture
from evaluate import evaluate
from report import result

QUERY = ('select distinct p."FacilityId" from jsonb_to_recordset($1::jsonb) as p("CustomerId" text, '
         '"FacilityId" text) where exists ( select 1 from customers c join loads l on l.customer_id=c.id '
         'join stops s on s.load_id=l.id and s.facility_id=p."FacilityId" '
         'where c.id=p."CustomerId" and not s.cancelled )')
NAME = "gpt-Conventional-both-12-2"


def observe(work):
    """Accept only the exact projection on one or two complete customer and facility images."""
    path = work / "Probe.cs"
    source = path.read_text()
    marker = "        // A key array can drive an owner search."
    if source.count(marker) != 1:
        raise ValueError("Changed probe")
    # DISTINCT over input images bounds the result even when many loads match.
    code = r'''
        if (Regex.Replace(sql.Trim(), @"\s+", " ") == """QUERY""" &&
            values is [string change] && TryPairs(change, "CustomerId", "FacilityId", out var images)
            && images.Length is 1 or 2)
            return;
'''.replace("QUERY", QUERY)
    path.write_text(source.replace(marker, code + marker))


def controls(matrix):
    """Run all native controls plus acceptance and rejection cases for this exact SQL."""
    extra = '''
const string lookup = """QUERY""";
const string single = """[{"CustomerId":"a","FacilityId":"f"}]""";
string two = single[..^1] + "," + single[1..];
foreach (var value in new[] {single, two})
{
    Observe(lookup, value);
    Check(probe.Unknown.Count == 0 && probe.Roots.Count == 0 && probe.ReverseLimits.Count == 0, "bounded images");
}
foreach (var value in new[] {"[]","bad","[{}]",two[..^1] + "," + single[1..]})
{
    Observe(lookup, value);
    Check(probe.Unknown.Count == 1, "invalid images");
}
Observe(lookup.Replace("distinct ", ""), single);
Check(probe.Unknown.Count == 1, "unexpected projection");
Observe(lookup.Replace("not s.cancelled", "true"), single);
Check(probe.Unknown.Count == 1, "missing filter");
'''.replace("QUERY", QUERY)
    with TemporaryDirectory() as temp:
        work = Path(temp)
        for name in ("Program.cs", "Probe.cs", "Controls.csproj"):
            shutil.copyfile(matrix / "observer-controls" / name, work / name)
        observe(work)
        program = work / "Program.cs"
        program.write_text(program.read_text().replace("Console.WriteLine(", extra + "Console.WriteLine("))
        output = capture("dotnet", "run", "-c", "Release", "-p:NuGetAudit=false", cwd=work)
        if "58 observer controls passed" not in output:
            raise ValueError(output[-500:])
        return sha(work / "Probe.cs")


def replay(base, matrix):
    """Replay the single unsupported query without altering its application or primary grade."""
    entry = next(r for r in read_json(base / "manifest.json")["schedule"] if r["name"] == NAME)
    prior = read_json(base / "grades" / NAME / "grade.json")
    if prior["kind"] != "unsupported":
        raise ValueError("Expected unsupported observation")
    digest = controls(matrix)
    target = base / "diagnostic" / digest / NAME
    if not (target / "grade.json").exists():
        evaluate(base / "locked", matrix, base / "live", entry, target, False, observe)
    current = read_json(target / "grade.json")
    if current["diagnosticProbe"] != digest or any(
        current[k] != prior[k] for k in ("name", "source", "scorer", "images", "calibration")
    ):
        raise ValueError("Changed replay inputs")
    row = dict(name=NAME, source=current["source"], **result(current, entry["stage"], NAME))
    dump(base / "pair_replay.json", dict(probe=digest, controls=58, runs=[row]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("matrix", type=Path)
    args = parser.parse_args()
    replay(args.base.resolve(), args.matrix.resolve())
