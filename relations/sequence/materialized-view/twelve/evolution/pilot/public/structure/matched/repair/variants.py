"""Create route-level repair tasks from the verified stage 16 submissions."""
from pathlib import Path
from cohesive_evals.evidence import read_json, sha
from visibility import replace

HERE = Path(__file__).resolve().parent
CASES = dict(clean=None, empty="EV-17-1", arrival="EV-16-2", visibility="EV-17-0",
             move="EV-14-2", masked="EV-17-2")
ARMS = ("Conventional","Cohesive")


def original(matched, arm):
    """Require the exact independently passing first pair including readback."""
    folder = matched/"labels/results"
    name = arm+"-1-1"
    row, = [r for r in read_json(folder/"results.json")["runs"] if r["name"] == name]
    path = folder/(name+"-final.cs")
    grade = row["final"]
    if (grade["kind"] != "passed" or grade["passed"] != 47 or not grade["reopened"]
            or sha(path) != grade["source"]):
        raise ValueError(name)
    return path


READER = '''.Input<DispatchLabel>("dispatch_labels", async (keys, limit, ct) =>
            {
                await using var cmd = new NpgsqlCommand(
                    "select id,name from dispatch_labels where id=any($1) and name<>'' limit $2", sql);
                cmd.Parameters.AddWithValue(keys.ToArray());
                cmd.Parameters.AddWithValue(limit);
                await using var rows = await cmd.ExecuteReaderAsync(ct);
                List<DispatchLabel> labels = [];
                while (await rows.ReadAsync(ct))
                    labels.Add(new(rows.GetString(0), rows.GetString(1)));
                return labels.ToArray();
            })'''

MASK = '''        if (before is Facility facility && after is Facility)
        {
            await using var check = new NpgsqlCommand("""
                select load_id from stops where facility_id=$1 and not route_hidden and load_id>$2
                and dispatch_label_id is null
                order by load_id limit $3
                """, sql);
            check.Parameters.AddWithValue(facility.Id);
            check.Parameters.AddWithValue("");
            check.Parameters.AddWithValue(1);
            if (await check.ExecuteScalarAsync() is null) return;
        }
'''


def variant(matched, arm, case):
    """Return a single application fault and its exact introducing line, or a clean control."""
    source = original(matched, arm).read_text()
    sdk = arm == "Cohesive"
    if case == "clean":
        return source, {}
    if case == "empty":
        marker = "and name<>''"
        old = '.Input<DispatchLabel>("dispatch_labels")' if sdk else "from dispatch_labels where id=any($1)"
        source = replace(source, old, READER if sdk else old+" "+marker)
    elif case == "visibility":
        if sdk:
            marker = "s => !s.Cancelled, useDispatchLabels: true"
            source = replace(source, "s => !s.RouteHidden, useDispatchLabels: true", marker)
        else:
            marker = 'useRouteVisibility ? " and not s.cancelled"'
            source = replace(source, 'useRouteVisibility ? " and not s.route_hidden"', marker)
    else:
        head, sep, route = source.partition("public sealed class RouteSearch")
        if case == "masked":
            marker = "and dispatch_label_id is null"
            guard = MASK
        elif case == "arrival":
            marker = "if (before is null && after is DispatchLabel) return;"
            guard = "        "+marker+"\n"
        elif case == "move":
            marker = "if (after is Stop) before = null;"
            guard = "        "+marker+"\n"
        else:
            raise ValueError(case)
        method = "public Task ApplyAsync<T>(T? before, T? after) where T : class"
        if sdk:
            old = method+" => view.ApplyAsync(before, after);"
            body = "        await view.ApplyAsync(before, after);"
        else:
            start = route.index(method)
            old = route[start:route.index("\n    }", start)+6]
            body = """        if ((after ?? before) is Load or Customer or Stop or Facility or FacilityAlias or DispatchLabel)
            await ApplyToPublishedAsync(scope => RefreshRouteChange(scope, before, after));"""
        new = method.replace("public Task","public async Task")+"\n    {\n"+guard+body+"\n    }"
        source = head+sep+replace(route,old,new)
    line, = [n for n,text in enumerate(source.splitlines(),1) if marker in text]
    return source, {case:line}
