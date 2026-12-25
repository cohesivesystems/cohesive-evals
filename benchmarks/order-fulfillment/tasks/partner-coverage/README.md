# I8 · Report coverage of incoming orders

[Product request](task.md) · [Direct parent](../partner-overrides/README.md)

This is the ingestion branch from I7. Both parent applications use the
I7 protocol. Neither takes any code or data from the six reconciliation
exercises. The first I8 implementation used a common application report
for both stores. The second pass keeps that code in the conventional build
and moves the Cohesive calculation into the SDK. Both schedules use the same
I7 handoff for their respective condition.

| Responsibility | Conventional | Cohesive |
|---|---|---|
| Bind source evidence | [Load the bounded manifest by partner](common/DispatchManifest.cs) | [Reuse the live feed address and format](cohesive/binding.patch) |
| Authorize the report | Console claim in the handler | [Existing ingestion review policy](cohesive/DispatchManifest.cs) |
| Observe progress and failures | [Read the live cursor and check issues](conventional/FeedProgress.cs) | An injected `ICursorCoverageReader` reads a single PostgreSQL snapshot |
| Compute the report | Deduplicate first deliveries, match the cursor and scan for holes | `CursorCoverage` owns these decisions in the SDK |
| Return HTTP results | Map the report and reject unknown cursors | Map the same fields and reject unknown cursors |

The service still owns source identity, dispatch evidence, access policy,
clock injection and public response shape. Provider history comes from
the independent manifest. No new tables are needed.

## Capability audit at the I7 pin

* The [conventional poller](../partner-backfill/conventional/PartnerSource.cs)
  persists the live continuation separately from the archive. I6 adds
  [point reads of carton issues](../partner-corrections/conventional/CartonIssues.cs).
* Cohesive's [ingestion ledger](https://github.com/cohesivesystems/cohesive/blob/7e54b993/src/Cohesive.Integrations/IngestionLedger.cs)
  exposes progress by flow, source, application and partition. I7 migrates
  a contract without consuming a page. Counting ledger revisions would
  count that migration as a delivery. Even a real page can carry duplicates.
* [Record isolation](https://github.com/cohesivesystems/cohesive/blob/7e54b993/src/Cohesive.Integrations/IngestionRecordIsolation.cs)
  records and resolves a specific issue. Its lookup requires an exact
  source, external ID and revision. The PostgreSQL registration supplies
  both readers. Separate reads do not guarantee a consistent snapshot
  during a concurrent commit. Grade at stable page boundaries.
* Neither checkpoint can reveal changes the warehouse has never seen.
  Use the same separate dispatch manifest for both conditions. The
  operator API must expose neither cursor tokens nor raw partner payloads.
  A bounded report can use point reads. A large report would benefit from
  a scoped batch read and a common read boundary.

## SDK follow-up

The I8 SDK (`9c40c031`) supplies both. `AddPostgresIngestion` registers a
repeatable-read implementation when the ledger and issue store share
the built-in PostgreSQL data source. It validates the checkpoint and
retrieves the exact open record/revision pairs in one batch. Custom
stores retain their own readers and provide point lookups by default.
The SDK test suite covers both paths. This exercise still grades stable
page boundaries and makes no latency comparison.

## Independent check schedule

Open each saved I7 application after the initial GET page and five carton
pages. Retain the two unresolved issues and one repaired issue from I6.
Pause GET before its second page. Release two more carton amendments,
including the quantity decrease that frees one stock unit. Correct the
later gap first, then the earlier one. Replay a bad copy. Resume GET last.
Separately, restore the same opening with a clock advanced by 37 seconds.
Keep both feeds configured and start no partner servers.

At each stable boundary compare the exact report against
[the independent ledger](coverage_oracle.py). Check original issue lookups
and public order histories separately. Compare database row versions around each pair of reads. Check the
live source traces for every advancement and replay. The live traces include idle polls. To detect hidden source calls, run a
separate restore with a one-hour interval. Wait for exactly one startup
poll on each channel. Four operator reads must add no calls. A lost fixture,
missing barrier or build failure cannot count as catching a planted defect.

The offline tests cover the distinction between processed, covered and
contiguous positions, source isolation, aging, correction and duplicate
delivery. Run `python3.11 -m unittest discover -s .` from this directory.

## Results

[Conventional evidence](conventional-results.json) · [Cohesive evidence](cohesive-results.json)

Both implementations returned the same reports. Eight distinct changes
were announced for the carton source. Positions four and six started
with unresolved issues.

| Carton feed | Processed | Covered | Through | Oldest outstanding age |
|---|---:|---:|---:|---:|
| Saved opening | 6 | 4 | 3 | 840 s |
| Both amendments received | 8 | 6 | 3 | 840 s |
| Position six corrected | 8 | 7 | 3 | 840 s |
| Position four corrected | 8 | 8 | 8 | 0 s |
| Another invalid copy | 8 | 8 | 8 | 0 s |

The other source stayed at one of two changes with 780 seconds of lag
until resumed. In a separate disconnected restart from the opening, lag
increased by exactly 37 seconds on each source. An unrecognized token
returned 503. A new source with the same two dispatches had zero coverage.

Each reference was tested with five individual defects. The conventional
controls edit the application calculation. The Cohesive controls break the
response projection or read boundary because the SDK now owns the
calculation. These test the grader. They do not measure SDK defect rates. Treating processed
as gap-free, reopening resolved issues and counting retries failed the
carton report. Ignoring pending work failed the paused report. Making a
hidden GET during each read added four calls to the quiet trace.

The first disconnected attempt removed the feed URLs, which also removed
the Cohesive issue endpoint. The report passed but the issue lookup returned
404. The corrected fixture leaves registrations intact and omits the two
upstream servers. Both implementations use the same fixture.

These are reference checks on bounded manifests. There is no performance
or agent-authoring result. Both arms ran on isolated restores of their I7 handoffs.
After the SDK review, a second run on 9c40c031 reproduced all grades
from 03ce066f, including the observed values for all five controls per arm.

## Reproduce

Complete [I7](../partner-overrides/README.md#reproduce). Keep that shell,
its paths, the two A2 checkpoints and the two I7 outputs. Each invocation
needs an unused output directory. Run the live checks with Docker.
Set `coverage_sdk` to the directory containing the 25 packages and
`dependency-manifest.json` for `0.1.0-eval.9c40c031`. The runner checks the
pinned manifest, verifies packages and regenerates the application lock
file offline before grading.

```sh
python3.11 "$tasks/partner-coverage/qualify_coverage.py" \
  "$scratch/overrides-conventional" "$scratch/conventional" "$scratch/coverage-conventional"
python3.11 "$tasks/partner-coverage/qualify_coverage.py" \
  "$scratch/overrides-cohesive" "$scratch/postgres" "$scratch/coverage-cohesive" \
  --sdk "$coverage_sdk"
python3.11 -m unittest discover -s "$tasks/partner-coverage"
```
