## AsOf owner refresh and compiled plan inspection

A visible child looks up the latest start at or before its instant, within
the partition selected by On. A missing key or time skips the lookup.
Check expiration after choosing the version. An expired winner leaves a
gap, even if an earlier version was open.

* Same partition and start in both images, including a rename. Refresh
  the union of the old and new validity windows. The later expiration
  wins. Either null end leaves the window open until the next start.
* Insert, delete, or change of partition or start. Include the gap after
  expiration because adding or removing a start can change the winning
  predecessor. Check each supplied image on its own timeline.

In both cases the start is inclusive. The next start in current history
and any applicable expiration are exclusive. Refresh each matching root
once even if a higher-priority value hides the change.

For example, a price starts at 100, expires at 120 and has a successor at
150. A rename affects [100, 120). Extending the end to 130 affects
[100, 130). Deleting the original version affects [100, 150).

Inspect the compiled relation without opening a store or supplying rows.

```csharp
foreach (var lookup in relation.InspectAsOf())
    Console.WriteLine(lookup.Describe());
```

Use PreviewAsync and AffectedRoots with sample rows to get concrete root IDs.
