"""Recheck unsupported alias observations separately from the frozen primary grades."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.runtime import capture
from evaluate import evaluate
from report import result

QUERY = ("select p.customer,p.facility from unnest($1::text[], $2::text[]) p(customer,facility) "
         "join customers c on c.id=p.customer where exists ( select 1 from stops s "
         "join loads l on l.id=s.load_id where s.facility_id=p.facility and "
         "l.customer_id=c.id and not s.cancelled ) limit 101")


SECOND = ("select p.c,p.f from unnest($1::text[], $2::text[]) p(c,f) join customers c on c.id=p.c "
          "where exists ( select 1 from loads l join stops s on s.load_id=l.id "
          "where l.customer_id=p.c and s.facility_id=p.f and not s.cancelled ) limit 101")


def observe(work):
    """Accept two additional paired projections under the existing parameter and size checks."""
    path = work / "Probe.cs"
    text = path.read_text()
    marker = "        switch (values)"
    if text.count(marker) != 1:
        raise ValueError("Changed observer")
    extra = """
        if (values is [string[] buyers, string[] sites] && buyers.Length == sites.Length &&
            buyers.Length is 1 or 2 && text is "QUERY" or "SECOND")
            return;
""".replace("QUERY", QUERY).replace("SECOND", SECOND)
    path.write_text(text.replace(marker, extra + marker))


def controls(matrix):
    """Exercise all native controls and reject unchecked shapes before any replay."""
    extra = """
foreach (var pairedChange in new[] {"QUERY", "SECOND"})
{
string[] keys = ["a", "b"];
Observe(pairedChange, keys, keys);
Check(probe.Unknown.Count == 0 && probe.Roots.Count == 0 && probe.ReverseLimits.Count == 0, "paired change");
Observe(pairedChange, keys, new[] {"x"});
Check(probe.Unknown.Count == 1, "unequal");
Observe(pairedChange, new[] {"a","b","c"}, new[] {"1","2","3"});
Check(probe.Unknown.Count == 1, "too many");
Observe(pairedChange.Replace("$2", "$1"), keys, keys);
Check(probe.Unknown.Count == 1, "repeated parameter");
Observe(pairedChange.Replace("limit 101","limit 102"), keys, keys);
Check(probe.Unknown.Count == 1, "wrong limit");
}
""".replace("QUERY", QUERY).replace("SECOND", SECOND)
    with TemporaryDirectory() as temp:
        work = Path(temp)
        for name in ("Program.cs", "Probe.cs", "Controls.csproj"):
            shutil.copyfile(matrix / "observer-controls" / name, work / name)
        observe(work)
        program = work / "Program.cs"
        program.write_text(program.read_text().replace("Console.WriteLine(", extra + "Console.WriteLine("))
        output = capture("dotnet", "run", "-c", "Release", "-p:NuGetAudit=false", cwd=work)
        if "60 observer controls passed" not in output:
            raise ValueError(output[-500:])
        return sha(work / "Probe.cs")


def replay(base, matrix):
    """Require matching application, containers and scoring program in the private run."""
    digest = controls(matrix)
    outcomes = []
    for entry in read_json(base / "manifest.json")["schedule"]:
        name = entry["name"]
        grade = base / "grades" / name / "grade.json"
        if not grade.exists() or read_json(grade)["kind"] != "unsupported":
            continue
        target = base / "diagnostic" / digest / name
        if not target.exists():
            evaluate(base / "locked", matrix, base / "live", entry, target, False, observe)
        prior = read_json(grade)
        current = read_json(target / "grade.json")
        if current["diagnosticProbe"] != digest or any(
            current[k] != prior[k] for k in ("name", "source", "scorer", "images", "calibration")
        ):
            raise ValueError(f"Changed replay inputs for {name}")
        outcomes.append(dict(name=name, source=current["source"], **result(current, entry["stage"], name)))
    dump(base / "diagnostic.json", dict(probe=digest, controls=60, runs=outcomes))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("matrix", type=Path)
    args = parser.parse_args()
    replay(args.base.resolve(), args.matrix.resolve())
