// Compile the exact call shape that selected a span overload in the submitted tests.
string[] before = ["a", "b"];
if (!before.SequenceEqual(await Snapshot("a", "b")) ||
    before.SequenceEqual(await Snapshot("b", "a")) ||
    before.SequenceEqual(await Snapshot("a")) ||
    before.SequenceEqual(await Snapshot("A", "b")) ||
    !before.SequenceEqual(await Snapshot("A", "b"), StringComparer.OrdinalIgnoreCase))
    throw new InvalidOperationException("Snapshot comparison changed sequence semantics.");

static async Task<string[]> Snapshot(params string[] rows)
{
    await Task.Yield();
    return rows;
}
