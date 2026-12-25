"""Adapt one archived starter pair for qualification without exposing either answer to authors."""
from cohesive_evals.evidence import read_json, sha
from visibility import replace


def starter(matched, slot):
    """Require a complete, unchanged first-repeat stage 16 final."""
    folder = matched/"labels/results"
    name = f"{slot['arm']}-{slot['trial']}-1"
    record, = [row for row in read_json(folder/"results.json")["runs"] if row["name"] == name]
    path = folder/(name+"-final.cs")
    final = record["final"]
    if final["source"] != sha(path) or final["passed"] != 47 or not final["reopened"]:
        raise ValueError(name)
    return path


def adapt(source, arm):
    """Apply exact edits to the first starter and reject stale anchors."""
    if arm == "Cohesive":
        edits = [
            ('.Input<DispatchLabel>("dispatch_labels")',
             '.Input<DispatchLabel>("dispatch_labels")\n            .Input<LabelEdition>("label_editions")'),
            ('            var labels = stops.Optional', '''            var issued = loads.Optional<LabelEdition>()
                .On(loads.Root, l => l.ManifestEdition, e => e.Edition)
                .On(stops, s => s.DispatchLabelId, e => e.LabelId)
                .For(stops, s => s.Id);
            var labels = stops.Optional'''),
            ('labels.Row.Name ??', 'issued.Row.Name ?? labels.Row.Name ??')]
    else:
        edits = [
            ('is DispatchLabel\n', 'is DispatchLabel or LabelEdition\n'),
            ('or FacilityAlias or DispatchLabel)', 'or FacilityAlias or DispatchLabel or LabelEdition)'),
            ('or FacilityAlias or DispatchLabel:', 'or FacilityAlias or DispatchLabel or LabelEdition:'),
            ('string? CustomerId)>()', 'string? CustomerId, string? Edition)>()'),
            ('select id,reference,customer_id from', 'select id,reference,customer_id,manifest_edition from'),
            ('rows[2] as string));', 'rows[2] as string, rows[3] as string));'),
            ('? id : null));', '? id : null), loads.ToDictionary(l => l.Id, l => l.Edition));'),
            ('ReadVisits(string[] owners, IReadOnlyDictionary<string, string?> customers)',
             'ReadVisits(string[] owners, IReadOnlyDictionary<string, string?> customers, IReadOnlyDictionary<string,string?>? editions = null)'),
            ('await Visits(owners, customers)', 'await Visits(owners, customers, editions)'),
            ('Visits(IReadOnlyList<string> ids, IReadOnlyDictionary<string, string?> customers)',
             'Visits(IReadOnlyList<string> ids, IReadOnlyDictionary<string, string?> customers, IReadOnlyDictionary<string,string?>? editions)'),
            ('        return stops.Select(s => new VisitRow', '''        var requested = stops.Select(s => (Edition: editions?[s.Owner], s.LabelId))
            .Where(k => k.Edition != null && k.LabelId != null).Distinct().ToArray();
        var issued = (await Read("""
            select e.edition,e.label_id,e.name from label_editions e
            join unnest($1::text[], $2::text[]) p(v,k) on (e.edition,e.label_id)=(p.v,p.k)
            """, requested.Select(k => k.Edition!).ToArray(),
            r => (Key:(r.GetString(0),r.GetString(1)), Name:r.GetString(2)),
            (object)requested.Select(k => k.LabelId!).ToArray())).ToDictionary(e => e.Key, e => e.Name);
        return stops.Select(s => new VisitRow'''),
            ('            VisitName(s.LabelId,', '''            editions?[s.Owner] is string edition && s.LabelId is string key &&
            issued.TryGetValue((edition,key), out var archived) ? archived :
            VisitName(s.LabelId,'''),
            ('            case DispatchLabel label when', '''            case LabelEdition when useRouteVisibility:
                var versions = images.OfType<LabelEdition>().Select(e => (e.Edition,e.LabelId)).Distinct().ToArray();
                query = """
                    select distinct l.id as root from stops s join loads l on l.id=s.load_id
                    join unnest($1::text[], $4::text[]) v(e,k) on (l.manifest_edition,s.dispatch_label_id)=(v.e,v.k)
                    where not s.route_hidden
                    """;
                args = [versions.Select(v => v.Edition).ToArray(), versions.Select(v => v.LabelId).ToArray()];
                break;
            case DispatchLabel label when''')]
    for old, new in edits:
        source = replace(source, old, new)
    return source
