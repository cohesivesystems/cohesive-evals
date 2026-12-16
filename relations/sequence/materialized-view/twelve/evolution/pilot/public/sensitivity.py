"""Diagnose primary unsupported grades only. Keep the native probe and original grades intact."""
from pathlib import Path
import os
import shutil
from tempfile import TemporaryDirectory

from turn import verify
from evaluate import evaluate
from report import result
from cohesive_evals.evidence import read_json, dump, sha
from cohesive_evals.runtime import capture

indexed = """select l.id from loads l join customers c on c.id=l.customer_id where c.id=($1::text[])[1] and l.id>$2 and exists(select 1 from stops s where s.load_id=l.id and s.facility_id=($1::text[])[2]) order by l.id limit $3"""
filtered = indexed.replace("and s.facility_id", "and not s.cancelled and s.facility_id")
exists = ("select distinct p.facility_id from jsonb_to_recordset($1::jsonb) "
          "p(customer_id text, facility_id text) where exists ( select 1 from stops s "
          "join loads l on l.id=s.load_id join customers c on c.id=l.customer_id "
          "where c.id=p.customer_id and s.facility_id=p.facility_id and not s.cancelled )")
extra = """
string[] pair = ["a","b"];
const string indexed = "QUERY";
Observe(indexed, pair, "L", 2);
Check(probe.Unknown.Count == 0 && probe.ReverseLimits.SequenceEqual([2]) && probe.Roots.Count == 0, "pair index");
Observe(indexed, pair, "L", 5);
Check(probe.ReverseLimits.SequenceEqual([5]), "expose actual page size");
Observe(indexed, new[] { "a" }, "L", 2);
Check(probe.Unknown.Count == 1, "incomplete pair");
foreach (var bad in new[] { indexed.Replace("[2]", "[1]"), indexed.Replace(">$2", ">$1"),
    indexed.Replace("limit $3", "limit 2"), indexed.Replace("order by l.id", "order by c.id") })
{
    Observe(bad, pair, "L", 2);
    Check(probe.Unknown.Count == 1 && probe.ReverseLimits.Count == 0, "invalid indexed page");
}
Observe("FILTERED", pair, "L", 2);
Check(probe.ReverseLimits.SequenceEqual([2]), "active stops only");
Observe("EXISTS", exact);
Check(probe.Unknown.Count == 0 && probe.Roots.Count == 0 && probe.ReverseLimits.Count == 0, "two images");
Observe("EXISTS", "[" + exact[1..^1] + "," + exact[1..]);
Check(probe.Unknown.Count == 1, "at most two change images");
Observe("EXISTS", "not json");
Check(probe.Unknown.Count == 1, "malformed images");
Observe("EXISTS".Replace("p.facility_id from", "p.customer_id from"), exact);
Check(probe.Unknown.Count == 1, "different projection");
""".replace("QUERY", indexed).replace("FILTERED", filtered).replace("EXISTS", exists)


def observe(work):
    """Recognize one indexed alias query and keep the existing reverse bound assertion."""
    path = work / "Probe.cs"
    code = path.read_text()
    marker = "        switch (values)"
    if code.count(marker) != 1:
        raise ValueError("Unexpected probe")
    start = '        // A key array can drive an owner search.'
    if code.count(start) != 1:
        raise ValueError("Unexpected source classification")
    # DISTINCT over at most two supplied images cannot return more than two facilities.
    code = code.replace(start, """
        if (text == "EXISTS" && values is [string json] &&
            TryPairs(json, "customer_id", "facility_id", out var rows) && rows.Length is 1 or 2)
            return;
""".replace("EXISTS", exists) + start)
    path.write_text(code.replace(marker, """
        if (values is [string[] { Length: 2 }, string, int actual] && text is "QUERY" or "FILTERED")
        {
            ReverseLimits.Add(actual);
            return;
        }
""".replace("QUERY", indexed).replace("FILTERED", filtered) + marker))


def controls(matrix):
    """Rebuild the native controls and twelve additional cases against one probe digest."""
    with TemporaryDirectory() as temp:
        work = Path(temp)
        for file in ("Program.cs","Probe.cs","Controls.csproj"):
            shutil.copyfile(matrix / "observer-controls" / file, work / file)
        observe(work)
        program = work / "Program.cs"
        program.write_text(program.read_text().replace("Console.WriteLine(", extra + "Console.WriteLine("))
        output = capture("dotnet", "run", "-c", "Release", "-p:NuGetAudit=false", cwd=work)
        if "62 observer controls passed" not in output:
            raise ValueError(output[-500:])
        return sha(work / "Probe.cs")


def main():
    """Recheck only sealed unsupported submissions. Validate matching source, grader and containers."""
    base = Path(os.environ["B"])
    matrix = Path(os.environ["M"])
    manifest = verify(base / "locked")
    digest = controls(matrix)
    print("62 controls passed", digest, flush=True)
    outcomes = []
    for entry in manifest["schedule"]:
        name = entry["name"]
        grade = base / "grades" / name / "grade.json"
        if not grade.exists() or read_json(grade)["kind"] != "unsupported":
            continue
        target = base / "sensitivity" / name
        if not (target / "grade.json").exists():
            evaluate(base / "locked", matrix, base / "live", entry, target, False, observe)
        prior = read_json(grade)
        current = read_json(target / "grade.json")
        if current["diagnosticProbe"] != digest or any(
            current[k] != prior[k] for k in ("name","source","scorer","images","calibration")
        ):
            raise ValueError(f"Changed replay inputs for {name}")
        outcomes.append(dict(name=name, source=current["source"], **result(current,entry["stage"],name)))
    dump(base / "sensitivity.json",dict(probe=digest, controls=62, runs=outcomes))


if __name__ == "__main__":
    main()
