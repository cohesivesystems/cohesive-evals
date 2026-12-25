    var before = await Snapshot(host.Http);
    // Await first. A span created by SequenceEqual cannot survive across await (CS4007).
    var after = await Snapshot(host.Http);
    Checks.That(before.SequenceEqual(after), "Reading inventory changed the snapshot");

    static async Task<string[]> Snapshot(HttpClient http) =>
        [await http.GetStringAsync("/inventory/pack-demo-sku")];
