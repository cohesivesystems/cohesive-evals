using Npgsql;

// Each rotation puts every mixed width in every launch slot twice per batch.
// Every wave requests 64 lines, including two popular units per buyer.
readonly record struct BasketMix(bool Mixed, bool Limited, bool First, int Rotation)
{
    static readonly int[] Pattern = [2, 10, 15, 5, 10, 2, 5, 15];

    internal static BasketMix For(int index, int trial, int round) =>
        new((index & 4) != 0, (index & 2) != 0, (index & 1) == 0,
            (trial + round + RunPairs.Clients) % RunPairs.Clients);

    internal int Width(int i) => Mixed
        ? Pattern[(i + i / RunPairs.Clients + Rotation) % RunPairs.Clients] : 8;
    internal int Stock => Limited ? 8 : 16;
    internal string Name => string.Join('-', Mixed ? "mixed" : "uniform",
        Limited ? "limited" : "full", First ? "first" : "last");
}

static partial class Fixture
{
    // Private keys occupy fourteen strips, followed by one shared key per wave.
    internal static async Task SeedMix(NpgsqlDataSource db, int count, int stock)
    {
        await Reset(db, 14 * count + count / 8, 16);
        await Execute(db, $"""
            UPDATE stock SET available={stock}
            WHERE tenant='local' AND substring(id FROM 4)::int >= {14 * count}
            """);
    }

    internal static Task VerifyMix(NpgsqlDataSource db, BasketMix mix, bool[] placed)
    {
        int count = placed.Length;
        for (int start = 0; start < count; start += RunPairs.Clients)
        {
            int taken = 0;
            for (int j = start; j < start + RunPairs.Clients; ++j)
                if (placed[j]) taken += 2;
            if (taken != mix.Stock) throw new InvalidDataException("Unexpected shared inventory consumption");
        }

        // Reconstruct the winning lines from buyer indices, independently of the
        // requests and the order in which their stock rows were locked.
        var winners = Enumerable.Range(0, count).Where(i => placed[i]).ToArray();
        return VerifyRows(db, 14 * count + count / 8, winners.Length,
            $"CASE WHEN n >= {14 * count} THEN {mix.Stock} ELSE 16 END", $"""
            SELECT i, j, 'sku'||CASE WHEN j=width-1 THEN {14 * count}+i/8 ELSE j*{count}+i END AS sku,
                CASE WHEN j=width-1 THEN 2 ELSE 1 END AS quantity
            FROM (
                SELECT i, CASE WHEN {mix.Mixed}
                    THEN (ARRAY[2,10,15,5,10,2,5,15])[1+((i+i/8+{mix.Rotation})%8)]
                    ELSE 8 END AS width
                FROM unnest(ARRAY[{string.Join(',', winners)}]) AS buyer(i)
            ) AS accepted CROSS JOIN LATERAL generate_series(0,width-1) AS line(j)
            """);
    }
}
