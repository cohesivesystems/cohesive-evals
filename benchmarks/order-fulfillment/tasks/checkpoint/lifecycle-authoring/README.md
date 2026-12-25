# Fulfillment lifecycle authoring

[SDK PR #648](https://github.com/cohesivesystems/cohesive/pull/648) introduces enum-backed machine declarations, domain handle discovery and grouped HTTP command mappings. The step-zero replay applies [the prior typed host](../typed-host/README.md), then [the new application delta](host.patch).

| Application C# lines | Conventional | Cohesive before | Cohesive after |
|---|---:|---:|---:|
| Authored | 521 | 768 | 754 |
| Source-generator output | 1 | 160 | 161 |

The process source generator copies the new enum import, adding one generated line. The domain loses nine lines across entity discovery, state mapping and action declarations. The HTTP backend loses five. The machine still declares the two guarded shipping edges and the transition still declares the quantity and hold checks and the update to the remaining quantity. Each command names its URL and public conflict code. The host can use a different success projection for shipping or an outcome-specific rejection for submit.

```csharp
Pack = orders.OnAction(lifecycle.Pack, (_, _) => false, true, revision: new("3"));
lifecycle.Command("Pack", "pack", domain.OrderTransitions.Pack, "OrderNotPackable");
```

## What the checks cover

- The [expected model](reference-model.json) comes from PR #155's explicit declarations. The same [compiled inspector](ModelReferences.cs) reads both models. It compares the domain revision, three entity shapes, both relationships, the machine reference and six transition references including partial shipment.
- The [packed lifecycle table](../../../evolution/packed/packing_checks.py) supplies expected responses for four commands in four states. Four more requests require an empty 404 for a missing order. The shipping and restart checks exercise the custom response.
- Each condition also runs the retained 130-path offline suite and three seeded traces totaling 180 inventory and reservation commands. The [comparison](evidence/comparison.json) records the trace hashes and per-file C# counts. This replay measures application structure and contract preservation.

## Reproduce

Use .NET 10, Python 3.13, the pinned PostgreSQL image and two fresh output directories. From the repository root, download the published packages to the local feeds. The tracked manifests and lockfiles pin their contents.

```sh
pilot=cross-layer/order-fulfillment/full-stack
gh release download eval-sdk-040166bc --repo cohesivesystems/cohesive --pattern '*.nupkg' --dir "$pilot/checkpoint/typed-host/sdk"
gh release download eval-sdk-287ed6fb --repo cohesivesystems/cohesive --pattern '*.nupkg' --dir "$pilot/checkpoint/lifecycle-authoring/sdk"
PYTHONPATH=. python3.13 "$pilot/checkpoint_pair.py" /tmp/before-lifecycle --typed-host
PYTHONPATH=. python3.13 "$pilot/checkpoint_pair.py" /tmp/after-lifecycle --lifecycle-authoring
```

Both reports use the same independent assertions. Application counts follow [the typed host's cloc protocol](../typed-host/README.md).
