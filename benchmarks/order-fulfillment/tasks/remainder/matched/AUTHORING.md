# Authoring cancel remainder from partial release

[Tracking #362](https://github.com/cohesivesystems/cohesive-evals/issues/362) · [Common request](../../driver/evidence/growth-05/remainder-task.md) · [Results](evidence/authoring/summary.json) · [Runtime comparison](README.md)

One fresh session per stack. Each frozen submission built, tolerated a
repeated upgrade on each restore, passed its own tests and matched all
310 checks on the [independent ledger](../grade.py). Only the two C#
sessions reported completion within budget.

| Session and counters | Stop | Seconds | Uncached input | Output | Charged | Cached input |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [Conventional C#](evidence/authoring/conventional/record.json) | Completed | 198.9 | 23,477 | 8,738 | 32,215 | 357,532 |
| [Cohesive C#](evidence/authoring/cohesive/record.json) | Completed | 199.4 | 27,875 | 8,321 | 36,196 | 467,232 |
| [Lean/Rust](evidence/authoring/lean-rust/record.json) | Budget | 273.6 | 50,195 | 10,452 | 60,647 | 1,176,359 |

| Frozen patch | Application | Migration | Production total | Tests |
| --- | ---: | ---: | ---: | ---: |
| [Conventional C#](evidence/authoring/conventional/submission.patch.gz) | 76 | 6 | 82 | 249 |
| [Cohesive C#](evidence/authoring/cohesive/submission.patch.gz) | 107 | 8 | 115 | 220 |
| [Lean/Rust](evidence/authoring/lean-rust/submission.patch.gz) | 74 | 34 | 108 | 249 |

Counts are net changes in nonblank lines, including comments. Application
counts include changed Lean or C# source. The upgrade script includes SQL.
Tests include the shell launcher and Python checks. Documentation, ignore
rules, fixed tools and pre-existing dependencies are excluded. The Lean
author wrote no Rust. Its upgrade checks the previous deployment pin,
backfills the cancellation count and installs the new pin under a lock.

## Interpretation

The biggest token difference was in uncached input. This pilot cannot
establish a typical cost or attribute it to SDK discovery, language or
tooling. The three sessions overlapped, so elapsed time includes shared
machine load and model latency. Charges follow the benchmark rule and
do not estimate a dollar bill.

The controller requested `gpt-6.2-sol` with medium effort, 45 minutes
and 60,000 uncached input plus output tokens. The meter counts output
once and stops at usage notifications. Lean/Rust crossed on update 29,
including 647 tokens beyond the limit. The grader received exactly the
source frozen at that stop with no repair or continuation. The retained
counters allow offline replay without publishing controller transcripts.

The [author harness](author.py) gives each disconnected workspace its own
partial-release source, restored archive, toolchain and invocation instructions.
The independently [timed reference services](README.md) use separate solutions.
No reference solution, controller history or grading script is mounted for
the author. The two .NET builds use offline dependencies. Lean receives a
prebuilt read-only SDK subset, a build command and a fixed Rust host.

[Grading](replay.py) rebuilds from pristine sources and restores each
database separately for two serial orders and three shipment races with
restarts and retries. These checks exercise the carried packed order and
an unknown order. They do not independently cover every rejection in the
request, such as unpacked or multi-reservation orders. Submitted tests
run separately on a fresh restore. The Lean test requires the documented
build and upgrade first. The .NET test scripts set up their own fixtures.

## Reproduction

From the evals root use the same absolute `out` and `pinned` directories
as the [runtime setup](README.md#reproduce). Offline evidence checks need
only Python 3.13 and this repository.

```sh
export PYTHONPATH="$PWD"
base="$PWD/benchmarks/order-fulfillment/tasks/remainder"
m="$base/matched"
python3.13 -B "$m/test_author.py"
```

For live replay use the [author environment](../../driver/environment/Dockerfile)
with the local image ID in the dispatch. Extract Lean 4.36.0 Linux aarch64
into `$out/toolchain` with the leading directory removed. Place the
Linux arm64 Z3 4.15.4 executable at `$out/z3`. Recorded SHA-256 values
for the release tar.zst and glibc 2.34 zip respectively are
`35471998152191ef809418ce5bf61f8fc5f209e5e3be05b48bdc4949fdb3e726` and
`9e832578e28d9ed51a79b97948728a874854a3c38ee49e7aae05e7d6e0e93508`.

```sh
export base lean="$pinned/lean" output="$out"
export image=$(cd "$m" && python3.13 -B -c 'from author import IMAGE; print(IMAGE)')
sh "$m/build-sdk.sh"
for arm in conventional cohesive lean-rust; do
  python3.13 -B "$m/author_report.py" --unpack "$m/evidence/authoring/$arm" "$out/frozen/$arm"
  python3.13 -B "$m/replay.py" "$out" "$arm" "$out/frozen/$arm" "$out/replay-$arm"
done
```

A new authoring sample consumes model tokens. Use Codex CLI 0.177.3 and
the corresponding Linux ARM64 exec server at `$binary`. Use fresh output
directories for each experiment. New samples can produce different patches.

```sh
for arm in conventional cohesive lean-rust; do
  python3.13 -B "$m/author.py" "$out" "$binary" "$arm" "$out/pilot"
  python3.13 -B "$m/replay.py" "$out" "$arm" "$out/pilot/$arm/frozen" "$out/grade-$arm"
done
python3.13 -B "$m/author_report.py" "$out" "$out/author-report"
```
