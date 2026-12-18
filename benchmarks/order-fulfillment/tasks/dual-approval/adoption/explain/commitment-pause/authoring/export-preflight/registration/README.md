# Registration and migration diagnostics on the frozen #355 submissions

[SDK #1047](https://github.com/cohesivesystems/cohesive/pull/1047) · [Evaluation prerelease](https://github.com/cohesivesystems/cohesive/releases/tag/eval-commitment-ba3f5041) · [Replay driver](../../registration_replay.py) · [Original results](../results.json)

**Two setup failures were diagnosable offline. The third required a PostgreSQL connection.** These are SDK checks on copies. No new author sessions or changes to first grades.

| Copy | Offline CLI and export | Read-only PostgreSQL preparation | Actual migration |
|---|---|---|---|
| [1 source](evidence/1-source.json) | `postgres.mapping.unboundKey` identifies `id` and lists `Id`. The existing approval rejection diagnostic also fired. | Blocked | Skipped |
| [1 CLI](evidence/1-cli.json) | All three services passed | `postgres.migration.42601` | Failed with 42601 |
| [2 CLI](evidence/2-cli.json) | `services.subjectSuccessConflict` names `pause-commitments` and identifies 202 and 204 | Blocked | Skipped |
| [2 source](evidence/2-source.json) | All three services passed | Passed | Passed twice |

Previously, 2 CLI failed before it could emit a report. The [shared adapter](registration.patch) wraps the original registration in `WebApplicationPreflight.BuildAsync`. The CLI and development exporter emitted identical check lists. Both failing exports left the snapshot intact. In 1 source the same invalid shared mapping surfaced in two service checks. Count it as one cause.

## What the migration check covers

The two service-ready copies expose their existing delivery schema command through a factory. [1 CLI](1-cli.patch) keeps its original DDL and positional insert together. [2 source](2-source.patch) keeps its DDL separate. Neither patch edits SQL or parameter values. Only an explicit validation connection enables the extra probe.

The driver restored the original database in a disconnected fixture and supplied a read-only connection to the CLI. The new policy table was absent both before and after preparation. The driver then ran the real write-capable migration. Only 2 source created the table and completed a second migration. Preparing this command cannot establish that later commands will succeed or that live application behavior is correct. We did not rescore the 27 behavioral checks.

## Reproduce

Follow the [original reconstruction](../REPRODUCE.md#regrade-without-authoring) through the tree hash check. Use the same Python path and private checkpoint. The driver validates each input and the published SDK before building a disposable copy. Direct output to a new directory.

```sh
work=$(mktemp -d)
gh release download eval-commitment-ba3f5041 -R cohesivesystems/cohesive -D "$work/feed"
python3.13 "$Q/registration_replay.py" "$X/archived" "$work/feed" "$DB" "$work/evidence"
diff -ru "$Q/export-preflight/registration/evidence" "$work/evidence"
python3.13 -m unittest discover -s "$Q"
python3.13 -m unittest test_pause
```
