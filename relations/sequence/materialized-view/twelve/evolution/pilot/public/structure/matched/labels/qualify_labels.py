"""Adapt one passing pair and qualify all eight unchanged implementations."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cohesive_evals.evidence import read_json, sha
from labels import evaluate, replace
from study import seal
from visibility_study import schedule


def starter(matched, slot):
    """Only accept a verified first-repeat final with a complete stage 15 pass."""
    folder = matched/"visibility/inferred/results"
    name = f"{slot['arm']}-{slot['trial']}-1"
    row, = [r for r in read_json(folder/"results.json")["runs"] if r["name"] == name]
    source = folder/(name+"-final.cs")
    final = row["final"]
    if (final["source"] != sha(source) or final["kind"] != "passed"
            or final["passed"] != 42 or not final["reopened"]):
        raise ValueError(name)
    return source


def adapt(source, arm):
    """Build a positive control, failing on any changed application anchor."""
    if arm == "Cohesive":
        edits = [
            ('.Open(name, RoutePlan', '.Input<DispatchLabel>("dispatch_labels").Open(name, RoutePlan'),
            ('s => !s.RouteHidden);','s => !s.RouteHidden, true);'),
            ('bool>> isVisible)', 'bool>> isVisible, bool route = false)'),
            ('        return stops.ProjectMany', '''        if (route)
        {
            var label = stops.Optional<DispatchLabel>(s => s.DispatchLabelId);
            return stops.ProjectMany(s => new Visit(s.Id, s.Sequence,
                label.Row.Name ?? aliases.Row.Name ?? sites.Row.Name)).OrderBy(v => v.Sequence);
        }
        return stops.ProjectMany'''),
            ('public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);\n}\n\npublic sealed class RouteSearch',
             'public Task ApplyAsync<T>(T? before, T? after) where T : class =>\n        (before ?? after) is DispatchLabel ? Task.CompletedTask : view.ApplyAsync(before, after);\n}\n\npublic sealed class RouteSearch')]
    else:
        edits = [
            ('            case AccountManager m:', '            case DispatchLabel:\n                return;\n            case AccountManager m:'),
            ('is Load or Customer or Stop or Facility or FacilityAlias)', 'is Load or Customer or Stop or Facility or FacilityAlias or DispatchLabel)'),
            ('case Stop or Facility or FacilityAlias:', 'case Stop or Facility or FacilityAlias or DispatchLabel:'),
            ('s.sequence,s.facility_id\n', 's.sequence,s.facility_id,s.dispatch_label_id\n'),
            ('Facility:r.GetString(3), Customer:', 'Facility:r.GetString(3), Label:r.IsDBNull(4) ? null : r.GetString(4), Customer:'),
            ('        return stops.Select(s => new VisitRow(s.Id, s.Owner, s.Sequence,', '''        var keys = useRouteVisibility ? stops.Select(s => s.Label).OfType<string>().Distinct().ToArray() : [];
        var labels = (await Read("select id,name from dispatch_labels where id=any($1)", keys,
            r => (Id:r.GetString(0), Name:r.GetString(1)))).ToDictionary(r => r.Id, r => r.Name);
        return stops.Select(s => new VisitRow(s.Id, s.Owner, s.Sequence,
            s.Label != null && labels.TryGetValue(s.Label, out var label) ? label :'''),
            ('            case Facility f:', '''            case DispatchLabel label when useRouteVisibility:
                query = "select distinct s.load_id as root from stops s join loads l on l.id=s.load_id " +
                    "where s.dispatch_label_id=$1" + VisibleStops;
                args = [label.Id];
                break;
            case Facility f:''')]
    for old, new in edits:
        source = replace(source, old, new)
    return source


def qualify(args):
    """Run reference pairs before spending time on unchanged negative controls."""
    slots = [s for s in schedule() if s["repeat"] == 1]
    folder = args.output/"controls"

    def one(slot):
        """Seal and execute one source in its own isolated fixture."""
        path = starter(args.matched, slot)
        if slot["name"].startswith("reference"):
            path = folder/(slot["name"]+".cs")
            path.write_text(adapt(starter(args.matched, slot).read_text(), slot["arm"]))
        seal(path, folder/slot["name"], slot["name"])
        evaluate(args, folder, slot)

    folder.mkdir(parents=True)
    refs = [dict(s,name="reference-"+s["arm"]) for s in slots if s["trial"] == 1]
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(one,refs))
        if all(read_json(folder/"grades"/s["name"]/"grade.json")["kind"] == "passed" for s in refs):
            list(pool.map(one,slots))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched","locked","matrix","binary","previous","output"):
        parser.add_argument(key,type=Path)
    qualify(parser.parse_args())
