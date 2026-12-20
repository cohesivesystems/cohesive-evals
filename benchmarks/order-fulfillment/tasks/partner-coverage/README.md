# I8 · Report coverage of incoming orders

[Product request](task.md) · [Direct parent](../partner-overrides/README.md)

This is the ingestion branch from I7. Both parent applications use the
I7 protocol. Neither takes any code or data from the six reconciliation
exercises. The checks below are a design and offline oracle. Live application
qualification remains pending.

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

## Independent check schedule

Open each saved I7 application after the initial GET page and five carton
pages. Retain the two unresolved issues and one repaired issue from I6.
Pause GET before its second page. Release two more carton amendments,
including the quantity decrease that frees one stock unit. Correct the
later gap first, then the earlier one. Replay a bad copy. Resume GET last.
Advance the test clock with no feed progress and repeat reads after restart.

At each stable boundary compare the exact report against
[the independent ledger](coverage_oracle.py). Check original issue lookups
and public order histories separately. Compare database row versions and
source traces across reads with the workers stopped. A lost fixture,
missing barrier or build failure cannot count as catching a planted defect.

The offline tests cover the distinction between processed, covered and
contiguous positions, source isolation, aging, correction and duplicate
delivery. Run `python3.11 -m unittest discover -s .` from this directory.
