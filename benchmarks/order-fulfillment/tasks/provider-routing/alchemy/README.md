# Partner reservation and warehouse routing on native Alchemy

This is a TypeScript reference on the native Domain checkpoint from
[#345](https://github.com/cohesivesystems/cohesive-evals/pull/345). Its predecessor ends
at search cutover. The first step below supplies the missing review history before any
reservation work. The original C# submissions, SDK replay and independent checks stay fixed.
These are development references. No authoring sessions or performance comparisons ran.

## Evolution

1. [Reviews](reviews.ts) and [host changes](reviews.patch) reuse the existing warehouse
   trigger and queue from [reassignment](../../reassignment/repairs/reviews.sql).
   The external writer changes PostgreSQL directly. The two consumers can pause
   independently. Three actual moves produce three retained reviews across replay.
2. [Partner reservation](partner.ts) adds a Domain aggregate and a policy to the
   [existing Effect Cluster host](partner.patch). The first accepted command
   emits Requested with its generated key. The aggregate serializes conflicting
   submissions. A replay compares only SKU and quantity. Confirm checks the key
   and makes receipt replacement illegal. The event and aggregate state remain in
   the cluster store. The HTTP adapter reconciles by key and posts only on a 404.
3. [P1](routing.patch) extends the same aggregate. New commands require a trusted
   provider. The stored intent permits a missing field because all v1 work belongs
   to North. The provider and wire key travel together through delivery. The server
   explicitly constructs the command from validated fields so a client cannot
   pick its own route. No SQL data migration is needed. The shared runner executes
   a comment-only migration twice. A [Domain Story](partner.test.js) also checks
   a conflicting retry, a stale confirmation and an attempted overwrite.

## Recovery and scope

The original policy-only version missed the five-second recovery deadline after
the provider committed and the app was killed. Reducing the cluster message poll
interval to 250 ms also missed it. The pinned Domain beta has a 60-second queue
drain lease in `src/DurableObjects.ts`. A shorter cluster poll cannot guarantee
a short takeover. The experiment did not trace the lease at the instant of either kill.

For this single-runner checkpoint the app first indexes the candidate order ID
in PostgreSQL, then sends the command. A crash between those writes leaves an
inert ID. There is no intent to deliver until the aggregate commits. On startup,
the app checks indexed aggregates with concurrency eight and removes confirmed
IDs. Live policy delivery uses ExternalSystem. Startup uses the same HTTP adapter
directly. Both use `settle`, which reads the accepted intent and confirms its key.
Concurrent lookups or attempts can overlap. Provider deduplication is required.
A large recovery backlog, permanent provider outages and simultaneous hosts are
outside these checks. The index can accumulate IDs until restart.

## Reproduction

Use a separate checkout of [the archived warehouse campaign](https://github.com/cohesivesystems/cohesive-evals/tree/9554b0f5fdea217d0d2f2da579be595b2e1936cd/benchmarks/order-fulfillment/campaigns/alchemy-warehouse-340)
to obtain the qualified `alchemy-native-search-reference` directory. The runner
pins its entire source manifest, checks both archive digests and records the
specific checkpoint hash because new dumps have different bytes. The original
local image was unavailable. Rebuild from the pinned Node base and package lock
with the same module path used by the offline harness.

```sh
# From the #520 checkout with parent set to that search reference directory
p=benchmarks/order-fulfillment/tasks/provider-routing/alchemy
temp=$(mktemp -d)
mkdir "$temp/image"
cp "$parent/work/"{Dockerfile,package.json,package-lock.json} "$temp/image/"
echo 'RUN ln -s /opt/preview/node_modules /node_modules' >> "$temp/image/Dockerfile"
docker build --iidfile "$temp/image.id" "$temp/image"
PYTHONPATH=. python3.11 "$p/qualify_alchemy.py" "$parent" "$temp/run" "$(cat "$temp/image.id")"
```

The Python adapter substitutes the locked Node build and launch commands in the
existing graders. It supplies the same appsettings file, site, process kill,
deadlines and network-isolated services. The single-provider workload runs
on its own restore. The P1 grader kills the unchanged single-provider host with
a second unresolved reservation. Each P1 case restores those same bytes and
checks both providers' attempts as well as their ledgers. Only the named behavior
can qualify a broken control. See [results](results.json) for hashes and counts.

Two live P1 passes produced the same five commitments and retained all three
reviews. South received four GETs on the first pass and three on the recorded
repeat. Both passes sent one POST to North and two to South during P1. Counts
exclude v1 traffic. This establishes correct routing and recovery for the tested
schedule. It does not establish exactly-once transport.
