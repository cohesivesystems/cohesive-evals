using Cohesive.Relations.Mapping;

namespace LoadSearch.Application;

static class LoadEditMapping
{
    static readonly RelationDtoMapping<LoadEdit, StoredLoadEdit> Mapping =
        RelationDtoMapping.Create((LoadEdit edit) => new StoredLoadEdit(edit.Id, edit.DispatchLane), maximumRows: 1);

    public static Task<StoredLoadEdit> MapAsync(LoadEdit edit, CancellationToken cancellation) =>
        Mapping.MapAsync(edit, cancellation);
}
