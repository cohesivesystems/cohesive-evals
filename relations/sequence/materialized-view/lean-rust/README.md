# Materialized Load Search in Lean and Rust

[Stage one](Stage1.lean) rebuilds a PostgreSQL index in pages of Loads.
[Stage two](Search.lean) adds a MongoDB Facility lookup to every Stop.
Stage three refreshes just the Loads affected by a Load or Stop change.
Stage four propagates Facility changes to every current Load owner.
All four use the same [pinned SDK](https://github.com/cohesivesystems/cohesive/commit/4746eff72727e6ecb66c95e2451971914c177df6).
The [record](report.json) covers MV-01 through MV-11, four negative controls,
source hashes, page sizes and observed key sets. This measures correctness.
It supplies no latency or agent-cost estimate.

## What the application declares

```lean
def Item := shape { Id : text, Sequence : integer, FacilityName : .nullable .text }
def Document := shape { Id : text, Reference : text, Stops : .collection Item }

def visits : Rooted.Relation Inputs Item := relation Inputs {
  from s in stops key s.id
  select {
    Id := s.id,
    Sequence := s.sequence,
    FacilityName := lookup optional f in facilities key f.id via s.facilityId select f.name
  }
}

def search : Rooted.Relation Inputs Document := relation Inputs {
  from l in loads key l.id
  select {
    Id := l.id,
    Reference := l.reference,
    Stops := collect {
      from s of visits
      where s.loadId == l.id
      orderBy s.sequence asc
    }
  }
}
```

The [relational compiler](https://github.com/cohesivesystems/cohesive/blob/4746eff72727e6ecb66c95e2451971914c177df6/lean/design/Relational.md)
checks both shapes. The same `visits` relation can drive a standalone
Stop query or supply the nested Items. Here `from s of visits` binds the
original Stop so the caller can filter by `loadId` without publishing it.
The collection orders Stops by sequence, then ID within each Load.
An absent Facility leaves the Stop in place and supplies JSON null.
The deployment binds the two owner tables to PostgreSQL and the directory
to MongoDB. The generic Rust host handles acquisition, projection, page
commits, promotion and point reads. The application has no Rust or SQL.

## Incremental maintenance

Stages two through four compile the same [relation](Search.lean) to identical
artifacts. The scorer commits source edits and the bridge forwards the
logical input name and complete before and/or after images to
[`mapping-backfill apply`](https://github.com/cohesivesystems/cohesive/blob/4746eff72727e6ecb66c95e2451971914c177df6/lean/design/Storage.md#refresh-a-published-rooted-projection).
The host derives owners from `l.id` and `s.loadId` and rereads current rows.
The bridge supplies no affected IDs.

* MV-06 inserts and edits a Load, adds a Stop, deletes the Load and then
  delivers an obsolete Stop edit. The last two point reads find no Load
  and issue no Stop or Facility queries.
* MV-07 moves a Stop from Z to Q at page size one. The server records two
  root batches, one Stop read per batch and one commit. Z becomes empty.
  Q requests `late` and `shared` together.
* MV-08 delivers an edit twice, advances the sequence and replays the old
  edit. The published sequence stays current. Each case ends with comparison
  against a fresh rebuild.

## Facility changes

The host records each distinct Facility request per Load in the PostgreSQL
generation, including requests that return no document. On a Facility
change, the [runtime](https://github.com/cohesivesystems/cohesive/blob/4746eff72727e6ecb66c95e2451971914c177df6/lean/design/Storage.md#reverse-lookup-changes)
pages through this index, then uses the usual bounded Load, Stop and
Facility readers. One transaction covers all pages of a delivery.

* MV-09 renames `shared`. Despite repeated visits in A, the point reads
  cover each owner once in batches `[A, B9]`, `[D, F]` and `[K]`. The
  terminal index probe after K finds no more owners.
* MV-10 inserts, deletes and recreates `late`. Each change targets Q,
  including after the Facility disappears.
* MV-11 reassigns a Stop, moves it to Z and deletes K. The remaining
  owners of `shared` are A, D and F. Both before and after a process
  restart, `east` refreshes A and Z, and `unused` reads no Loads or Stops
  and issues no Facility find.

## How the observations work

The [bridge](Bridge.cs) implements the scorer contract and starts a fresh
host per request. [probe.py](probe.py) stages the stock cases, fixture,
contract and write trigger. It adjusts the two storage names and binds
the observer in a disposable copy of the scorer entry point. All eight
conditions run against separate databases with the conventional package lock.

The Rust drivers run outside the C# listeners. The disposable PostgreSQL
fixture enables JSON statement and disconnect logging. Administrator
queries isolate one session per build or delivery and check keyset boundaries, scan
limits, Stop owner keys, document batches and intervening commits.
From stage two the fixture enables profiling in its disposable MongoDB database.
A separate observer reads the server profile by client application name.
It records the actual `_id.$in` key arrays and checks the limit of 101.
Catalog discovery is excluded. This instrumentation assumes the small fixture
fits in the profiler and each result fits in its first cursor batch.
The scorer derives expected requests from its own fixture, compares all
published rows and checks the public read path.

* With seven Loads and page size one, six pages issue a Facility find.
  The first requests `east` and `shared` once each despite repeated visits.
  Load Q requests `late` and retains a Stop with a null name. Z has no Stops.
* At page size five there are two finds. The first requests `east` and
  `shared` across all five owners, the second only `late`.
* Overflow on the second page leaves A and B9 staged, the cursor at B9 and
  no published candidate. Cold reads of a successful build work with the
  three source tables renamed and no directory resource.

The stage one control binds Stops to a view truncated to one row. MV-02
detects a wrong persisted document for A. Stage two reuses the C# SDK
[mutation](../scorer/defects.py) on a private bridge copy. It drops unmatched
Stops on public reads. MV-04 detects the wrong document for Q while the
compiled model stays unchanged.

The stage three control drops the before image of Stop updates in the bridge. Only
MV-07 fails. The move refreshes Q and skips Z. PostgreSQL traces record
the actual root array binds, including misses, and check the point-read
limit and transaction boundary. The scorer also checks unrelated writes
via a trigger. The [offline tests](test_evidence.py) reconstruct the 14
successful deliveries from the recorded traces.

Stage four compiles a [storage fault](TruncateOwners.cs) only into the
private control. As in the C# SDK fixture, it deletes dependencies beyond
the first owner page before delivering a Facility change. The probe
requires the removed IDs to be D, F and K for MV-09 and F for MV-11.
Both checks report an unexpected root refresh. An injection error cannot
count as a behavioral failure. The offline checks also verify the actual
cursor, limit, point keys, directory reads and commit count for each
of the nine Facility deliveries, including the two cold-process changes.

The fixture keeps inputs stable during each run of the host. Automatic
change capture, recovery qualification and Carrier maintenance remain
outside these four stages.

## Reproduce

Run from the evals repository root with Python 3.13, .NET 10, Docker, Rust
and the Lean toolchain available. The SDK checkout must contain the pinned
commit. Both output directories must be new. The build uses a Git archive
so local SDK edits are excluded.

```sh
export PYTHONPATH=.
task=relations/sequence/materialized-view/lean-rust
docker pull postgres:17.10-alpine3.24
docker pull mongo:8.0
python3.13 "$task/prepare.py" /path/to/cohesive /tmp/load-search-sdk
python3.13 "$task/probe.py" /tmp/load-search-sdk /tmp/load-search-result
python3.13 -m unittest discover -s "$task" -p test_evidence.py
```

The probe writes `report.json` only after all eight conditions qualify. Failure
diagnostics and build logs stay in the chosen output directory. The last
command checks the committed report offline.
