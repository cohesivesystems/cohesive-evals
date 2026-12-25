# Pooled page reads and command reuse

[SDK #806](https://github.com/cohesivesystems/cohesive/pull/806) cut pooled allocation from **2,860 to 1,763 B/page** in the native matrix. In the comparison that interleaves the SDK revisions on a single pool, **p99 improved 2.7%** and p50 improved 0.9%. C# still led by 4.3% at p99 and 4.6% at p50.

## Did pooling explain the larger gap?

The [merged matrix](control/summary.json) showed a pooled p99 gap of 18.2% to C#. The [matched baseline](before/sessions.json) put it at 1.0% pooled and 2.1% retained. Comparing the first number to the last mixes two experiments. In the matrix each reader gets 128 pages per round, so the second slowest sets p99. The matched study rotates four 128-page blocks per reader per round and uses the sixth slowest of 512. Other operations also run between page batches in the matrix. A larger pooled gap to C# did not reproduce consistently.

The [phase profile](sites/summary.json) checked 73,728 pages across three direct Linux clients, each running one request at a time. After six warmup rounds each client ran 12 measured rounds. The [driver](profile.patch) checks every row and empty result at four cursors. The [SDK markers](sdk.patch) cover synchronous setup, command creation, binding, execution to first reader, consumption, reader disposal and the remaining work up to task completion. SDK materialization follows reader disposal, while C# constructs its result during consumption. Compare their combined costs. Only command creation and binding use thread-local allocation counters, both before any await.

| Reader | Command setup B/page | Execute longest among 184 slowest pages | Median round p99 outside Execute, µs |
| --- | ---: | ---: | ---: |
| C# pooled | 824 | 180 | 9.46 |
| SDK pooled | 992 | 179 | 20.65 |
| C# retained | 24 | 183 | 5.83 |
| SDK retained | 0 | 182 | 15.56 |

The prepared statements captured in all 18 socket runs show the same parameter shapes. The SDK binds tenant and cursor. C# embeds the fixture tenant and binds only the cursor. Creating and binding these commands from scratch costs the SDK 168 extra bytes. The measured interval includes the command itself and all parameters, so it cannot attribute that entire difference to one slot.

For each arm the slowest 1% is selected by total duration across all 18,432 calls. The last column sums all non-execute stages on each call before taking percentiles. Timing overhead and differing boundaries make these diagnostic measurements unsuitable for measuring the change itself.

## What happens during execution

The [socket study](../socket/README.md) isolates pool reset work by switching it off only in dedicated diagnostic pools. Each revision ran three trials in each of three modes, with 4,608 calls per arm per mode. Normal scheduling includes worker dispatch in socket wait. The split diagnostic changes scheduling to time the handoff separately. Logged PostgreSQL durations overlap client time.

With normal scheduling, 317 of 400 µs on the merged SDK’s slowest commands went to socket wait, compared with 280 of 341 µs for C#. Each tail contains the two slowest commands in each 128-call round. In the split run the SDK tail averaged 381 µs waiting for socket data and 147 µs in worker handoff. In the logged run, PostgreSQL reset, bind and execute averaged 37.6, 11.3 and 21.5 µs in the SDK tail versus 39.2, 8.1 and 21.1 µs for C#.

| Normal scheduling | Calls needing multiple receives with resets | With resets disabled | Paired command p99 change disabling resets |
| --- | ---: | ---: | ---: |
| [Merged SDK](before/socket/summary.json) | 2,254 | 0 | −12.4% |
| Merged run C# | 1,774 | 0 | −11.5% |
| [Candidate SDK](after/socket/summary.json) | 1,371 | 0 | −12.5% |
| Candidate run C# | 1,090 | 0 | −14.6% |

Pooled reads can receive reset results separately from the query, adding another wait. Retained reads skip the intervening reset. The reset intervention changes backend work, response size and scheduling together. It explains a shared pooling cost and cannot establish that resets caused a stable SDK-specific gap. Disabling resets risks leaking state across borrowers, so the production change preserves them.

## What changed

[6691cf69](https://github.com/cohesivesystems/cohesive/commit/6691cf695cf2dac666708d56cc7e773753c90697) addresses the largest controllable allocation in ordinary array reads. The prepared reader keeps at most one idle [Npgsql data-source command](https://github.com/npgsql/npgsql/blob/v10.0.3/src/Npgsql/NpgsqlDataSourceCommand.cs). Each execution still opens a connection and reader disposal returns it to the pool. The reader clears parameter values and [detaches plan state](https://github.com/npgsql/npgsql/blob/v10.0.3/src/Npgsql/NpgsqlCommand.cs#L179-L204) before handing the command to another caller. A failed command is discarded and concurrent callers can create their own. Transactions and explicit sessions bypass the spare. Normal reset, row and UTF-8 byte limits stay in force.

## Interleaved comparison

The [crossover](crossover/summary.json) compares unmodified SDKs in one Linux process with one Npgsql pool, PostgreSQL backend and plan cache. Its [driver](../crossover/profile.patch) rotates the four readers at each cursor. Each of three independent trials warmed up for eight rounds and measured 36 rounds of 512 checked pages per reader, 221,184 measured pages in total. The [labels](../pool-cross/profile.patch) identify the earlier row decoder (`inline`, 94685fae), the merged SDK (`merged`, e2febcd5), the candidate (`direct`, 6691cf69) and hand-written C#.

| Candidate vs merged | Trial 1 | Trial 2 | Trial 3 | Median of 108 paired ratios | Faster rounds |
| --- | ---: | ---: | ---: | ---: | ---: |
| p50 | −0.96% | −1.09% | −0.67% | −0.93% | 81 |
| p99 | −2.18% | −1.99% | −4.27% | −2.69% | 69 |

Each percentage uses ratios within rounds. The merged and candidate p99 gaps to C# were 4.7% and 4.3%. Medians of ratios against different baselines need not compose.

## Uninstrumented checks

The four-way study uses the same application and compares like ownership policies. Values are medians of within-round SDK/C# ratios minus one. Allocation columns show the median across rounds for each reader.

| Study | p50 vs C# | p99 vs C# | SDK B/page | C# B/page |
| --- | ---: | ---: | ---: | ---: |
| [Merged pooled](before/sessions.json) | +4.6% | +1.0% | 2,858 | 2,553 |
| [Candidate pooled](after/sessions.json) | +4.6% | +4.5% | 1,765 | 2,557 |
| Merged retained | +5.9% | +2.1% | 1,373 | 1,364 |
| Candidate retained | +4.4% | −3.1% | 1,373 | 1,364 |

The matched pooled p99 gap widened in this study. Individual candidate trials ranged from −3.6% to +7.1% pooled and −9.9% to +5.3% retained. These trials rotate C# and both connection policies within each process, but the two SDK versions run in different processes.

All nine [native matrix](native/summary.json) operations passed the existing regression checks. The pooled gap to C# moved from +18.2% to +3.4% at p99 and +6.9% to +10.5% at p50. Absolute p99 rose for both readers, from 164 to 270 µs for C# and 199 to 272 µs for Cohesive. Use the interleaved run to estimate the SDK change. Matrix allocation fell 38.4%. It was 31.0% below C# by the median paired ratio and lower in all 36 rounds.

## Reproduction

Use .NET 10, Python 3.13, Docker and a Cohesive checkout containing all three commits. Run from the eval repository root with `sdk` set to the absolute checkout path. The [matrix](../matrix/Program.cs) uses PostgreSQL 17.10 and one caller inside the Docker VM. These results do not measure HTTP throughput or concurrent requests.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
study="$probe/pool-read"
work=$(mktemp -d)
run_page_study() {
    python3.13 -B "$probe/profile_allocations.py" "$@"
}

# Verify the archived results offline.
run_page_study "$study/native" --study matrix --baseline "$study/control"
run_page_study "$study/sites" --study pool-read --baseline "$study/control"
run_page_study "$study/crossover" --study pool-cross --baseline "$study/native"
python3.13 -B "$probe/order/test_prepared.py" -k pool_read

# Collect fresh measurements, one process at a time.
for revision in e2febcd5ad0fa59f95d051dded024c2232255d0f 6691cf695cf2dac666708d56cc7e773753c90697
do
    target="$work/$revision"
    run_page_study "$sdk" --study matrix --revision "$revision" --work "$target"
    base="$target/results"
    case "$revision" in
        e2febcd5*) diagnostic=pool-read ;;
        *) diagnostic=pool-cross ;;
    esac
    run_page_study "$sdk" --study "$diagnostic" --baseline "$base" --work "$target/$diagnostic"
    run_page_study "$sdk" --study socket --baseline "$base" --work "$target/socket"
    for trial in first second third
    do
        run_page_study "$sdk" --study page-session --baseline "$base" --work "$target/$trial"
    done
done
```
