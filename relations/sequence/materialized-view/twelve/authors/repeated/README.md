# Load Search with a runnable SDK example

[Authoring #234](https://github.com/cohesivesystems/cohesive-evals/issues/234) repeated the [stage-seven pilot](../README.md) three times per arm and model. [Holdout #235](https://github.com/cohesivesystems/cohesive-evals/issues/235) graded those same files separately. The [results](results.json) link each trial to its source, prompt and input fingerprints, budget stop, token counters and both grades.

All 36 files passed the original eleven checks on their original dependencies. All 36 passed the extended replay with the SDK substitution described below. Median charged tokens include uncached input and output. Each cell contains three fresh attempts.

| Configuration | GPT-6.2-sol | Claude Sonnet 5.5 |
| --- | ---: | ---: |
| Conventional C# | 13,264 | 32,042 |
| Cohesive v3 (#741) | 52,362 | 22,230 |
| Cohesive grouped v4 (#749) | 24,970 | 26,867 |
| Conventional TypeScript | 17,380 | 18,362 |
| Effect | 22,386 | 16,701 |
| Alchemy Domain | 17,232 | 18,644 |

Each TypeScript median was below both SDK medians for the same model. Conventional C# used the fewest charged tokens for GPT and the most for Claude. One GPT v3 attempt stopped at 61,796 tokens at the first reported crossing of 60,000. The other 35 completed. GPT v3 ranged from 14,915 to 61,796. The third GPT v3 session logged a connection reset during cleanup. Its submission, completed session and token events reconciled.

Both SDK arms received the same [runnable catalog](https://github.com/cohesivesystems/cohesive/tree/0c54052fd3fe9901f5a73c81d8754239a07b8edf/eng/examples/rooted-page). Only the SDK prompt and workspace changed. All twelve SDK submissions used four Collection calls. GPT reached the budget in both unguided SDK pilot attempts and one of six guided attempts. The earlier pilot had one trial per cell and ran separately. A randomized guide-on versus guide-off comparison on one fixed SDK would isolate the effect.

## Extended replay

The [extra checks](../Holdout.cs.txt) run after the original schedule. They exercise three sibling collections of 100 items each alongside three visits and an absent optional lookup, move a shipment and delete it from its new owner, then fault on the final page of a five-owner change. The scorer checks rollback, retry and redelivery. Skipping the wide rebuild, deletion or retry independently failed the corresponding check.

Both original SDK references exited 134 with “Out of memory.” in the 3 GiB sandbox. A missing optional target triggered Cartesian expansion. We kept those runtime failures and replaced only Cohesive.Relations.dll for the SDK holdout using [#771](https://github.com/cohesivesystems/cohesive/pull/771). Each original adapter and storage binding stayed in place. All six references passed before author replay. The 14-check scores describe these replay environments. The original SDKs have no passing qualification for this schedule.

## Reproduce

Follow the [pilot setup](../README.md#reproduce) through creation of the Linux Node runtime. Use absolute paths. Set GUIDE to eng/examples/rooted-page at the linked revision, RUNS and CAL to fresh scratch paths, and RELATIONS to the Release net10.0 Cohesive.Relations.dll built from faa7818cd315d3be2970193c2263c90bfd04489b. From relations/sequence/materialized-view run

```sh
for trial in 1 2 3; do
  for model in gpt claude; do
    for arm in csharp parent candidate conventional effect alchemy; do
      folder="$RUNS/$trial/$model-$arm"
      case "$arm" in
        parent|candidate) set -- guided.py --guide "$GUIDE" ;;
        *) set -- campaign.py --modules "$R/node/node_modules" ;;
      esac
      script=$1
      shift
      python3.13 "twelve/authors/$script" "$folder" "$model" "$arm" --builds "$BUILDS" --binary "$BIN" "$@"
    done
  done
done
python3.13 twelve/authors/repeat.py grade "$RUNS" "$R" "$CAL"
python3.13 twelve/authors/repeat.py calibrate "$RUNS" "$R" "$CAL" --relations "$RELATIONS"
python3.13 twelve/authors/repeat.py holdout "$RUNS" "$R" "$CAL"
python3.13 twelve/authors/report.py "$RUNS" "$BUILDS" "$GUIDE" "$R" "$CAL" "$RUNS/results"
```

Use the pinned revisions in results.json. The report checks manifests and counters against local files. Rebuilding binaries can change their hashes. Raw controller sessions stay outside the repository.
