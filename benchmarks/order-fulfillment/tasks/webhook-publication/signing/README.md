# W3 · Signed customer deliveries

The [contract](task.md) and receiver were fixed in `b22aa4269` before the senders. These are developer references descended from [W2](../subscriptions/README.md). There were no agent sessions or token measurements.

## Results

All three senders authenticated one shipment for A and B and one cancellation for A before the crash. After A rotated, the two independent inboxes verified the same bytes and identities again and committed no duplicate effects. The third start stayed quiet.

| Reference | A attempts / commits | B attempts / commits | Deliberate fault detected |
| --- | --- | --- | --- |
| Conventional C# | 5 / 2 | 3 / 1 | Used A's credential for B |
| Cohesive | 4 / 2 | 2 / 1 | Left B unsigned |
| Alchemy | 4 / 2 | 2 / 1 | Appended one space after signing A's payload |

Each reference also passed W1 rollback and lost-reply recovery, 310 inherited checks and all four W2 schedules. Retries are scheduler-dependent. [Evidence](results.json) separates the behavioral grade, the additional startup probes, inherited checks and deliberately broken copies. Each host exited on a missing B credential and on a short B secret. The same binary served requests before and after restoring valid configuration. Those probes establish refusal and recovery without interpreting exception wording.

## Responsibilities

- Both .NET hosts reuse [credential loading](Credentials.cs). [Conventional](conventional.patch) validates the key, signs the serialized buffer and sets the headers. [Alchemy](alchemy.patch) validates at startup and signs the UTF-8 string posted by its delivery effect.
- [Cohesive](cohesive.patch) selects a credential per recipient and applies `SignWith` to the existing shipment and cancellation bindings. The SDK validates the credential, serializes once, signs the same bytes on each attempt and writes the headers. No key material enters the event or the cursor.
- The [receiver](signed.py) verifies raw bytes with its own active key before decoding JSON. It stores the byte digest and public label with each observation. W2 still checks event identity, authorized topics and receiver commits. Keys are generated fresh and installed in temporary files. Rotation assumes a stopped sender. Credential distribution, live rolling updates and timestamp-based replay protection are outside this exercise.

## Reproduction

Prepare the three unchanged W2 roots using [their instructions](../subscriptions/README.md). Use the W2 root as `parents`. Supply a directory containing the 23 pinned W3 SDK packages and dependency manifest as `feed`. This SDK is a local evaluation build of `b4c1828a`. The packaging command uses the SDK repository at `sdk` and the eval repository at `evals`.

```sh
s="$w/signing"
parents="$scratch/w2"
out="$scratch/w3"
feed="$out/feed"
python3.11 "$evals/benchmarks/order-fulfillment/packaging/build-packages.py" "$sdk" \
  --revision b4c1828ac9655c7a502117445f593794a3ba3152 --version 0.1.0-eval.b4c1828a \
  --extra-root src/adapters/Cohesive.Adapters.Postgres.Integrations/Cohesive.Adapters.Postgres.Integrations.csproj \
  --output "$feed"
cp "$out/dependency-manifest.json" "$feed/"
python3.11 "$s/test_signing.py"
python3.11 "$s/prepare_signing.py" conventional "$parents/conventional" "$out/conventional"
python3.11 "$s/prepare_signing.py" cohesive "$parents/cohesive" "$out/cohesive" --feed "$feed"
python3.11 "$s/prepare_signing.py" alchemy "$parents/alchemy" "$out/alchemy"
for arm in conventional cohesive alchemy; do
  python3.11 "$s/qualify_signing.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm.json"
  python3.11 "$w/verify.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm-w1.json"
  python3.11 "$w/subscriptions/qualify_subscriptions.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm-w2.json"
done
python3.11 "$s/check_configuration.py" "$parents" "$out"
python3.11 "$s/check_signing_controls.py" "$parents" "$out" "$out/controls"
```

A local repack may produce different archive bytes. Preparation deliberately rejects a different manifest. Use the exact recorded feed for reproduction.
