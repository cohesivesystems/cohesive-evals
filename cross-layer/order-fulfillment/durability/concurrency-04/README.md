# Temporal .NET in the six-condition comparison

[Issue #214](https://github.com/cohesivesystems/cohesive-evals/issues/214) adds six new Temporal .NET author turns to the [previous 30](../concurrency-03). The [comparison](results.md) includes pass counts, token usage and individual evidence links. The [session rows](sessions.json) retain the original 30 records unchanged.

## Findings

All six Temporal .NET submissions passed recovery, concurrent admissions, native effects and their submitted suites. [GPT turn 2](temporal-dotnet/gpt2/session.json) crossed the budget at 102,410 charged tokens. Its frozen submission passed without a retry. The other five turns finished within budget.

Temporal .NET averaged 85,516 charged tokens per submission. Relative to Durable Task on the same C# starter, Claude used more (80,914 vs 74,964) and GPT used less (90,117 vs 100,572). The two Durable Task joint failures were both Claude inventory cases. Temporal TypeScript averaged 67,901 charged tokens and passed jointly in five of six turns.

See the [C# budget and test investigation](diagnostics) for the input breakdown, submitted test designs and isolated crash hook replays.

## What is held constant

Temporal .NET uses the conventional C# application, .NET 10 SDK, PostgreSQL seed interface, participant test command, evaluator hooks, one-host constraint and 45-minute or 100,000-token budget. Its [project overlay and lock](../reference/temporal-dotnet) replace the Durable Task packages with [Temporalio 1.23.0](https://www.nuget.org/packages/Temporalio/1.23.0). The remaining C# starter files have identical hashes. A fresh blank database export for each turn carries its own timestamp and digest.

The TypeScript and .NET Temporal conditions use the same pinned local Temporal server, default namespace and loopback address. Their language SDKs, starter applications, migrations and participant test commands differ. Each recovery case, inventory burst and native probe gets fresh services. The scheduler history reader verifies completed activity IDs. A PostgreSQL trigger independently verifies the committed debit and separate refund on the compensation path.

Joint requires passing all eleven recovery cases, both inventory bursts and both native effects probes on the same submission. The participant suite is separate. Each model has three turns per condition. Only Cohesive receives the caller audit and external observer. The earlier conditions were run at a different time. This small comparison cannot isolate language effects or establish a ranking.

## Reproduction

From the repository root, use the [matched prerequisites](../matched-02#reproduction). Populate the local NuGet cache once from the locked dependency set. The benchmark containers use an offline feed.

```sh
export PYTHONPATH="$PWD"
cd cross-layer/order-fulfillment/full-stack/driver
pins=../../durability/reference/temporal-dotnet
scratch=$(mktemp -d)
cp ../../conditions/conventional/{Directory.Build.props,global.json} "$scratch/"
cp "$pins/packages.lock.json" "$scratch/"
cp "$pins/Fulfillment.Application.csproj.overlay" "$scratch/Fulfillment.Application.csproj"
(cd "$scratch" && dotnet restore --locked-mode -p:NuGetAudit=false)
```

Set `provider` to `claude` or the Linux Codex exec server path, and use a new `out` directory for each turn. The first call spends a model turn. The second evaluates its frozen output. Use the corresponding [Claude setup](../claude-01) and [GPT setup](../matched-01).

```sh
python3.13 matched_durability.py temporal-dotnet "$provider" "$out"
python3.13 matched_durability.py temporal-dotnet "$provider" "$out" --grade-to "$out/evidence"
```

Run `python3.13 matched_report.py` to regenerate the tables and `python3.13 -m unittest discover` to replay the archived source patches and verify the grades offline.
