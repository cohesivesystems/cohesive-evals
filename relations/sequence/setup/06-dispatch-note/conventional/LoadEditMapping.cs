namespace LoadSearch.Application;

static class LoadEditMapping
{
    public static Task<StoredLoadEdit> MapAsync(LoadEdit edit, CancellationToken cancellation)
    {
        cancellation.ThrowIfCancellationRequested();
        return Task.FromResult(new StoredLoadEdit(edit.Id, edit.DispatchLane));
    }
}
