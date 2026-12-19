namespace Cohesive.Relations.Authoring;

public sealed partial class RootedRelation<TResult>
{
    // Diagnostic only. Build backwards so traversal follows the original provider order.
    sealed class ChildPositions
    {
        readonly Dictionary<string, int> first;
        readonly int[] next;

        public ChildPositions(PageInput input, int roots)
        {
            next = new int[input.Rows.Length];
            first = new(Math.Min(roots, next.Length), StringComparer.Ordinal);
            for (var i = next.Length - 1; i >= 0; i--)
            {
                var owner = input.Owners(i).Single();
                next[i] = first.GetValueOrDefault(owner, -1);
                first[owner] = i;
            }
        }

        public int First(string owner) => first.GetValueOrDefault(owner, -1);
        public int Next(int index) => next[index];
    }
}
