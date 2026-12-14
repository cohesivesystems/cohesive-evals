# Trusted callers and an executable recovery example

[Issue #220](https://github.com/cohesivesystems/cohesive-evals/issues/220) follows the [discovery experiment](../concurrency-05). The [results](results.md) and [session records](sessions.json) compare six new Cohesive submissions with the six earlier discovery-only submissions. The new configuration changes the ASP.NET adapter, guidance, example and optional log wrapper together. There are three turns per model per configuration. The comparison cannot isolate the effects of individual changes.

## Findings

Five of six new submissions passed every check, compared with three of six for discovery alone. Both groups passed all independent checks. Claude improved from two to three passing participant suites and GPT from one to two. Each new passing suite includes a process kill and restart. [GPT 2](trusted/gpt2/tests.json) reached the budget without submitting a project. It still passed the independent checks. The new six ran 132 successful caller checks in total.

Five applications used AddAcceptedProcessAuthorization, including all three GPT submissions. [Claude 3](trusted/claude3/submission.patch) implemented its own ASP.NET policies. The previous discovery group also had perfect caller results, so this run demonstrates uptake and compatibility without establishing an authorization pass-rate improvement.

Mean charged tokens fell from 102,008 to 100,710 (about 1.3%). GPT averaged 99,267 and Claude 102,153. Five turns hit the token limit. The [third GPT submission](trusted/gpt3/session.json) finished at 95,186. Mean later uncached input fell by 471 tokens. Recorded shell output per turn fell for GPT (341,471 to 239,384 bytes) and rose for Claude (117,786 to 129,879). Five GPT command lengths were missing in the earlier group and twelve in the new group. The redacted traces cannot establish use of the log wrapper. There is little evidence of a substantial reduction in token cost.

Keep this setup available as an opt-in configuration. A larger interleaved comparison would help distinguish a real test completion improvement from variation between runs.

## Why two callers were admitted

Both [scaffold Claude 2](../concurrency-05/scaffold/claude2/callers.json) and [combined Claude 3](../concurrency-05/both/claude3/callers.json) accepted a write from a reader. Their local enrichers assigned a privileged demo principal to HttpContext.User. The final host enricher then read the demo permissions when constructing the trusted context.

We replayed the original submissions with their original dependencies, changing only that assignment to preserve an already authenticated principal. Both passed all 22 caller checks across two host starts. See the [first change](diagnostics/claude2.patch) and [audit](diagnostics/claude2.json), and the [second change](diagnostics/claude3.patch) and [audit](diagnostics/claude3.json). The controls explain those failures. They do not qualify a privileged anonymous fallback for a production service. All original scores stand.

## Updated inputs

[SDK PR #679](https://github.com/cohesivesystems/cohesive/pull/679) exposes AddAcceptedProcessAuthorization for direct endpoint mapping. The host supplies the accepted API and service authorization before Build and passes the returned resolver to MapServiceAcceptedProcess. Both ASP.NET policies use the corresponding service operation and final trusted OperationContext. The host controls authentication, enrichment and denial handling. The [adapter pin](dependency-manifest.json) uses the [backport](https://github.com/cohesivesystems/cohesive/tree/eval-sdk-f6f7e271) against the original dependency versions, with matching application and observer locks.

The [index](SDK-INDEX.md) points to the [Echo service](DURABLE-EXAMPLE/Program.cs) and [recovery harness](DURABLE-EXAMPLE/Recovery.cs). A writer obtains a receipt. The harness kills the host and starts a replacement on the same scheduler. A reader retrieves the original result before any resubmission. Duplicate admission must return the same location. The example checks that a reader cannot write and a writer cannot poll. Echo may finish before termination. This is a restart and retention check, with the independent evaluator still responsible for forcing precise crash points.

The [shell wrapper](brief.sh) stores full logs in /tmp and shows at most 20 lines and 3,000 bytes of command output. It preserves the command's exit code. Its use is optional. The [offline smoke](smoke.json) records the tested file hashes, the successful restart run and a noisy failing command returning 7. No recovery project is preinstalled in the application.

## Protocol

The author task, 100,000 charged token or 45 minute limit, initial database, service images and independent grading contract match discovery-only. Later input excludes opening and cached input. The durability score requires eleven recovery checks, both inventory bursts and both native effects probes. Independent adds the separate caller checks. Complete adds the participant suite. Build failures are distinguished from behavioral failures. The [provider interruption](interrupted.json) occurred before any usage update. It was excluded and retried in a clean directory after the reset.

From the driver directory with the [matched prerequisites](../matched-02#reproduction) and repository root on PYTHONPATH, use the following for one new author turn followed by grading. Set provider to claude or the Linux Codex exec server path and out to a fresh directory.

```sh
python3.13 matched_durability.py cohesive "$provider" "$out" --experiment trusted
python3.13 matched_durability.py cohesive "$provider" "$out" --grade-to "$out/evidence"
```

Within the staged workspace with the scheduler running, use `sh brief.sh dotnet run --project DURABLE-EXAMPLE`. Regenerate the archived report offline from the driver directory with `python3.13 matched_report.py` and check the records with `python3.13 -m unittest discover`.
