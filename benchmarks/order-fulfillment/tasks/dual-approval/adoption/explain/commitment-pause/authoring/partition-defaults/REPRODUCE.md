# Repeat the partition defaults trial

Follow the [response mapping setup](../operation-results/REPRODUCE.md). Set `U` to the sealed #383 run with its starter and CLI. Its private traces and candidate trees are required only for the matched report. Keep the same absolute paths for `Q`, `DB`, `SRC`, `BIN` and module search path. Use a fresh `work` directory.

```sh
gh release download eval-commitment-ca7af52e -R cohesivesystems/cohesive -D "$work/feed"
T="$work/run"
args=("$T" "$U" "$DB" "$SRC" "$BIN")
python3.13 "$Q/defaults_trial.py" stage "${args[@]}" --feed "$work/feed" || exit 1
python3.13 "$Q/defaults_trial.py" gate "${args[@]}" || exit 1
for phase in 0 1 2 controls; do
  python3.13 "$Q/prepare.py" "$phase" "$T" "$U" "$work/feed" "$DB" "$SRC" || exit 1
done
python3.13 -m unittest test_session_services test_pause
python3.13 -m unittest discover -s "$Q"
```

The trial used `pin` once before dispatch. Preserve the published assignment. The next block starts **four paid turns**. Grade only after each slot freezes. Keep the private grades outside all participant mounts.

```sh
python3.13 "$Q/defaults_trial.py" start "${args[@]}" || exit 1
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$Q/defaults_trial.py" grade "${args[@]}" --slot "$slot" || exit 1
done
python3.13 "$Q/defaults_trial.py" report "${args[@]}"
```

To regrade without new turns, use the public patch procedure in the guide setup with this starter and these results. Use clean output paths. Keep the second-site check separate.

## Partition preflight control

Apply the [first CLI text patch](../set-input/submissions/1-cli.patch) to clean copies of each starter. Remove the SQL initialization method and call. Beside the persistence singleton register the explicit callback below on both. Preserve the table definition and every business rule.

```csharp
builder.Services.AddPostgresPartition(site, p =>
    p.Ensure(domain.PartnerCommitmentPolicies,
        new PartnerCommitmentPolicy(PartnerCommitmentPolicy.PolicyId, p.Key + "-other", false)));
```

With the new SDK also try the following in place of the callback, once as shown and once with the same wrong suffix on the constructor key.

```csharp
storage.Entity(domain.PartnerCommitmentPolicies, mapping,
    initialForPartition: key => new PartnerCommitmentPolicy(PartnerCommitmentPolicy.PolicyId, key, false));
builder.Services.AddPostgresPartition(site);
```

Use the original mapping expression. For each variant, run registration_trial.compiled_host with its validation environment, then sandbox and export. Check the returned statuses and exit codes against [preflight.json](preflight.json). Database state and HTTP behavior use separate fixtures.

## Separate diagnostics

Use disposable copies of reconstructed submissions. Compare hashes with [diagnostics.json](diagnostics.json) before interpreting the probes.

- On 1 source, run only `control.authority` on two separate copies. In one, add `writer.WriteBoolean(nameof(value.IsEmpty), value.IsEmpty);` after `writer.WriteStartObject();` in PartnerCommitments.cs. In the other, replace the empty route list and three-parameter binder on both pause and resume with the body-free `caller =>` binder. Leave the Process unchanged.
- On 1 CLI run `dotnet run --project tests/Fulfillment.Tests` and `python3 tests/verify-partner-commitments.py` with the carried database and search archive. Repeat on fresh fixtures after running the application with `--migrate-only`.
- For each starter and edited application, compile with the checkpoint author image and fixture keys. Restore only the checkpoint search archive, leaving PostgreSQL unavailable on loopback. Use the host from tests/verify-pick-list.py. Probe for Active on /warehouse-publications and an empty list on /locations/absent-location/pick-list. Record failure before readiness separately from a wrong response. Inspect the startup log for the delivery worker, partition transaction and retry frames.
