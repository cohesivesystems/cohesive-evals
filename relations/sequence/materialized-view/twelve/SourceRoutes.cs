// Experimental fragment staged inside PostgresRootedView. Only for the frozen
// twelve-input schema with single string keys and at most one intermediate table.
internal Dictionary<string, (string Table, string Lookup)> Bindings { get; init; } = [];
Dictionary<string, string>? sourceRoutes;

Dictionary<string, string> CompileSourceRoutes()
{
    var contract = relation.Plan.InputContract;
    var result = new Dictionary<string, string>();
    string Column(RelationQueryTraversalInputContract edge)
    {
        var path = edge.Definition.SourceReference;
        if (path.Segments.Length != 1) throw new NotSupportedException();
        return Quote(JsonNamingPolicy.SnakeCaseLower.ConvertName(path.ToString()));
    }

    foreach (var edge in contract.Traversals)
    {
        var root = $"r.{key}";
        string from = $"{table} r";
        string lookup;
        if (edge.FromShape == contract.Sources.Single().Shape)
            lookup = edge.Input.Direction == RelationshipTraversalDirection.Inverse
                ? root : $"r.{Column(edge)}";
        else
        {
            var parent = contract.Traversals.Single(p => p.Result == edge.From);
            if (parent.FromShape != contract.Sources.Single().Shape ||
                edge.Input.Direction == RelationshipTraversalDirection.Inverse)
                throw new NotSupportedException();
            var binding = Bindings[parent.Input.Id.Value];
            var join = parent.Input.Direction == RelationshipTraversalDirection.Inverse
                ? root : $"r.{Column(parent)}";
            from += $" join {binding.Table} p on p.{binding.Lookup}={join}";
            lookup = $"p.{Column(edge)}";
        }
        // Query the referencing side even when the target is missing or deleted.
        result.Add(edge.Input.Id.Value, $"select distinct {root} from {from} " +
            $"where {lookup}=any($2) and {root}>$1 order by {root} limit $3");
    }
    return result;
}
