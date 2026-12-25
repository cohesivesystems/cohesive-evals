// Planted application defect. Add closed receipts back into the open list.
var ledger = http.RequestServices.GetRequiredService<IIngestionLedger>();
var issues = http.RequestServices.GetRequiredService<IIngestionIssueStore>();
var entry = await ledger.ReadAsync(manifest.Address, ct);
foreach (var key in manifest.ProcessedKeys(entry)!.Value.ToArray())
{
    var issue = await issues.FindAsync(key, ct);
    if (issue is { Resolved: true })
        report = report with { Unresolved = report.Unresolved.Add(new(key.RecordId, key.Revision, issue.Reason, 0)) };
}
