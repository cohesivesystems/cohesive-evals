"""Exercise reviewed adaptations and unmodified stage 14 starters before dispatch."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from study import plan, seal
from visibility import evaluate, replace
from cohesive_evals.evidence import read_json, sha


def base(matched, slot):
    """Require a complete primary grade and a hash-matched broad stage 14 implementation."""
    folder = matched/"broad/results"
    name = "gpt-{arm}-matched-14-{trial}".format(**slot)
    row, = [r for r in read_json(folder/"results.json")["runs"] if r["name"] == name]
    path = folder/(name+".cs")
    if sha(path) != row["source"] or row["kind"] != "passed" or row["passed"] != 38 or not row["reopened"]:
        raise ValueError(name)
    return path


def adapt(source, arm):
    """Make a minimal positive control from the first implementation per arm."""
    if arm == "Conventional":
        source = replace(source, 'const string Visible = " and not s.cancelled";',
                         'string Visible => this is RouteSearch ? " and not s.route_hidden" : " and not s.cancelled";')
        return replace(source, "!s.Cancelled", "this is RouteSearch ? !s.RouteHidden : !s.Cancelled")
    source = source.replace("var visits = Visits(loads, customer);","var visits = Visits(loads, customer, true);",1)
    source = replace(source,"RootedBinding<Load, Customer> customer)","RootedBinding<Load, Customer> customer, bool route = false)")
    return replace(source, "var stops = loads.Children<Stop>(s => s.LoadId).Where(s => !s.Cancelled);",
                   """var children = loads.Children<Stop>(s => s.LoadId);
        var stops = route ? children.Where(s => !s.RouteHidden) : children.Where(s => !s.Cancelled);""")


def qualify(args):
    """Check new behavior on both stacks before running the old negative controls."""
    def one(slot):
        """Seal and grade one reference or unchanged application."""
        source = base(args.matched, slot)
        if slot["name"].startswith("reference"):
            path = args.output/(slot["name"]+".cs")
            path.write_text(adapt(source.read_text(),slot["arm"]))
            source = path
        seal(source,args.output/slot["name"],slot["name"])
        evaluate(args.locked,args.matrix,args.output,slot,args.output/"grades"/slot["name"])

    args.output.mkdir()
    slots = [dict(s,stage=14) for s in plan() if s["repeat"] == 1]
    references = [dict(s,name="reference-"+s["arm"]) for s in slots if s["trial"] == 1]
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(one,references))
        if all(read_json(args.output/"grades"/s["name"]/"grade.json")["kind"] == "passed" for s in references):
            list(pool.map(one,slots))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched","locked","matrix","output"):
        parser.add_argument(key,type=lambda p:Path(p).resolve())
    qualify(parser.parse_args())
