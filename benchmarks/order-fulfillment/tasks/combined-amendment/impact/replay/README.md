# C3 with offline provider selection and event matching

[Original comparison](../README.md) · [Planner](Impact.cs) · [Runner](run_replay.py) · [Evidence](results.json)

The Cohesive replay starts from the sealed C3 application at eval revision
`6753cb6a1`. Only its package references, lock file and planner change.
The task, grader, C2 snapshots, policy profiles and negative controls stay fixed.
The conventional and Alchemy results below come from the original qualification.

| Application | Planner lines | Application lines added / removed from C2 |
|---|---:|---:|
| Conventional C# | 39 | 57 / 5 |
| Cohesive original | 116 | 134 / 4 |
| Cohesive replay | 69 | 87 / 4 |
| Alchemy | 35 | 45 / 4 |

Planner counts include blank lines. Application counts include hosting and
authorization and exclude package, grader and SDK changes. The SDK changed
55 production lines added and 8 removed across two existing files. No author
sessions, token measurements or performance comparisons were made.

* Each permitted offer names a connection explicitly. The offline selector
  uses the same `Choose` policy without registering HTTP providers. The policy
  still accepts the original base URL for the forbidden-probe control.
* `WhereEquals` freezes a configured scalar as a literal in the subscription.
  A missing origin or destination restriction omits that predicate.
* `Matches` checks the proposed emission directly. The app declares the move
  guard, expects one proposed event per accepted move, selects enabled
  subscriptions and returns sorted names. It still owns access checks and
  response shaping. This predicts eligibility only. It cannot establish
  account availability, provider acceptance or eventual delivery.

All 19 scheduled forecasts including restart observations matched the original
responses, including their C2 previews. All 19 repeats with forged hints passed.
The database witnesses saw no committed application changes. There were no
extra upstream calls or downstream requests. The original preference fault
predicted harbor instead of delta and the availability probe caused four
forbidden requests. Both failed at their original assertions.

The inherited upgrade passed all five pages and restart. All five executed
assignments on disposable restores matched. The evidence references the
original plan table by ID and keeps each new dump digest separately.

## Repeat the run

Use Python 3.11 and the original Docker images. Set `first` to the Cohesive
C1 handoff directory, `second` to its C2 grade directory and `third` to its
qualified C3 grade directory. Set `feed` to the unpacked evaluation feed
including dependency-manifest.json. The runner verifies the manifest hash
and relocks a disposable copy. Use fresh output directories for each run.

```sh
python3.11 run_replay.py "$first" "$second" "$third/reference" "$feed" "$out"
python3.11 ../check_inherited.py "$first" "$second" "$out"
python3.11 -m unittest discover -s .
```

Run each control separately. Require a behavioral failure with the recorded
assertion and observed value. A setup or build failure is inconclusive.

```sh
python3.11 run_replay.py "$first" "$second" "$third/reference" "$feed" "$out-preference" --control preference
python3.11 run_replay.py "$first" "$second" "$third/reference" "$feed" "$out-probe" --control probe
```

The evaluated feed was built with the following command. A new build must
match the recorded manifest to reproduce this pin.

```sh
python3.11 "$evals/benchmarks/order-fulfillment/packaging/build-packages.py" "$sdk" \
  --revision c8fd7e9effab1cc9255aac0ef290841c76d28939 --version 0.1.0-eval.c8fd7e9e \
  --extra-root src/adapters/Cohesive.Adapters.Postgres.Integrations/Cohesive.Adapters.Postgres.Integrations.csproj \
  --output "$feed"
cp "$feed/../dependency-manifest.json" "$feed/"
```
