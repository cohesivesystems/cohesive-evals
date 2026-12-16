# Order Details from PostgreSQL to Web JSON

**The main benefit is lower allocation on large reads.** Keep the streaming DTO reader as the general default. For a service already returning that DTO unchanged as Web JSON, the new writer saved 24–32% of managed bytes at 512 children. The latency advantage was small and inconsistent.

## Warm HTTP latency

Mean of 24 round medians in microseconds. Each cell covers 720 requests after an initial 3,000 untimed calls per host. These are serialized Kestrel requests over loopback with Npgsql and PGlite 0.6.3 (PostgreSQL 19 on WebAssembly). Native PostgreSQL latency, concurrency and throughput remain unverified.

| Npgsql | Children | Conventional C# | Streaming DTO | Direct JSON | Direct wins vs DTO |
|---|---:|---:|---:|---:|---:|
| Auto-prepare | 8 | 312 | 321 | 323 | 13/24 |
| Auto-prepare | 512 | 738 | 890 | 862 | 14/24 |
| Default | 8 | 569 | 772 | 758 | 15/24 |
| Default | 512 | 1,091 | 1,345 | 1,360 | 14/24 |

On prepared calls at 512 children the writer reduced the mean by 3.2% and remained 16.7% slower than conventional C#. With default settings it was 1.1% slower than the DTO. Changes of this size warrant repetition on native PostgreSQL. [Summary](evidence/steady/summary.json), [auto-prepared samples and plans](evidence/steady/prepared.json), [default samples and plans](evidence/steady/default.json).

## Warmup sensitivity

The [first prototype](evidence/study/summary.json) copied scalar values out of a boxed scratch row into tuples. It skipped child constructors but grew a fresh list on each invocation. With 120 initial warmup calls it took 1,225 µs vs 1,113 µs for prepared 512-child reads and allocated 207 vs 193 kB with sequential IDs.

The [second version](evidence/typed/summary.json) decodes eligible subsequent rows with typed getters and reuses one cleared list. With the same short warmup it still took 996 µs vs 900 µs. The longer trial above used the same binaries. The variation between runs makes a broad speedup claim premature. Compare arms within each trial.

## Managed allocation

Median of five process-wide batches of 100 calls, after a separate warmup batch. KiB per call through backend read, JSON encoding and HTTP result construction, before writing to the socket. This isolated diagnostic uses the original 3,037-child fixture, independently of HTTP timing. The two runs of the final binary share the same [allocation measurement](evidence/typed/allocations/checked.json).

| Children | Streaming DTO | Direct JSON | Change |
|---|---:|---:|---:|
| 0 | 5.95 | 6.47 | +8.8% |
| 8 | 8.74 | 8.38 | −4.1% |
| 512 sequential IDs | 197.14 | 134.42 | −31.8% |
| 512 random IDs | 208.11 | 157.97 | −24.1% |

## What changed

The [application patch](writer.patch) selects a reader once at registration. The launcher passes each service label in `ORDER_DETAILS_READER` so the DTO control and the writer can use the same application build. The two Cohesive hosts use identical DLLs, SQL, Bind messages, indexes and fixtures. The conventional service retains its original query and serialization. The [indexed dataset](../indexes/README.md) has 35,805 reservations.

The writer uses the query mapping and Web JSON metadata to compile a tuple decoder and a UTF-8 writer. It retains the first parent row. Fully buffered rows with a matching text parent and all child fields present can bypass the boxed scratch row. The checked decoder handles other rows. Children still need buffering because ordinal ordering, duplicate conflicts and public limits must be resolved before the first response byte. The reader skips child DTOs and keeps the canonical fallback. Availability continues to use the typed DTO path.

The three trials checked 25,920 timed statuses and response bodies against one another. Untimed assertions covered independent fixture expectations, missing parents, empty collections, Unicode ordering and 1,000 vs 1,001 reservations. [Public limits](evidence/steady/boundaries/checked.json) passed at 1,000,000 and 1,000,001 bytes on both endpoints. The [guard](evidence/steady/guard/checked.json) disallows canonical fallback. A separate rerun on the same adapter also checked the JSON delegate at eight decoded rows and 344 bytes and rejected seven rows or 343 bytes. The SDK tests include escaped strings, conflicting duplicates, late fallback and overlapping readers.

## Reproduce

Use the development SDK identified by the [build manifest](evidence/steady/sdk.json). Tests and documentation changed after timing. The first prototype is historical. Run from the evaluation checkout.

```sh
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
export PYTHONPATH="$PWD"
for trial in study typed steady; do
  python3.13 -B "$probe/json/compare_json.py" --verify "$probe/json/evidence/$trial"
done
work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --web-json --sdk "$COHESIVE_SDK"
cd "$work"
npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
python3.13 -B guard.py --engine pglite
python3.13 -B limits.py conditions boundaries --engine pglite
python3.13 -B compare_json.py --steady
python3.13 -B allocations.py --engine pglite
python3.13 -B compare_json.py --summarize
```

To repeat the short warmup trial use a fresh build directory and omit `--steady`.
