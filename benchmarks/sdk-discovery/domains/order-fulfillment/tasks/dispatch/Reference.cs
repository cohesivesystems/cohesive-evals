using Cohesive.Relations.Authoring;
using Cohesive.Relations.IR;
using Cohesive.Relations.Model;

public static class Solution
{
    public static async Task<Manifest[]> Manifests(Shipment[] shipments, Stop[] stops)
    {
        var branch = RelationQuery.Expression().Rooted<Shipment>(s => s.Id);
        var children = branch.Children<Stop>(s => s.ShipmentId);
        var relation = branch.Project<Manifest>().Identity(d => d.Id)
            .Collection(d => d.Visits, children, c => c.Id, d => d.Id, child =>
            {
                child.Field(d => d.Position, children, c => c.Position);
                child.OrderBy(d => d.Position);
            }).BuildRelation(new("manifest"));
        var sources = new RootedPageSources().Bind<Stop>((keys, _) =>
            Task.FromResult(stops.Where(s => keys.Contains(s.ShipmentId)).ToArray()));
        var page = await relation.ReadPageAsync(shipments, sources,
            new(Math.Max(1, shipments.Length), shipments.Length + stops.Length + 1, shipments.Length + stops.Length + 1));
        return page.Rows.ToArray();
    }
}
