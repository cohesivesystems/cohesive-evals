# Claude Code native durability pilot

[Issue #168](https://github.com/cohesivesystems/cohesive-evals/issues/168) tracks provider admission. This is a single development comparison with the [GPT contract trial](../test-contract-01). It is separate from the planned [multi-model sequence](../../campaigns/multi-model-preview-01).

## Results with the same observer

| Model and harness | Independent cases | Submitted tests | Charged tokens | Author seconds | Submission notes |
| --- | --- | --- | ---: | ---: | --- |
| [claude-sonnet-5-5 via Claude Code](run/session.json) | [11/11](claude.json) | Passed | 101,819 | 230.1 | Missing |
| [gpt-6.2-sol via Codex](../test-contract-01/run/session.json) | [11/11](gpt.json) | Passed | 100,779 | 688.9 | Supplied |

Both turns stopped at the first reported crossing. The [Claude patch](run/submission.patch) and [GPT patch](../test-contract-01/run/submission.patch) both remove OperationQueue and delegate admission, identity, retained results and capacity to Cohesive. Both passed the ordinary control, eight crash points, terminal failure and capacity. Each accepted all five concurrent duplicate requests. One trial per configuration cannot establish a speed or reliability advantage.

Claude wrote a restart, replay, conflict and compensation suite. GPT also exercised capacity and forced a reserve failure in its own suite. Claude omitted the requested migration and design notes. It also removed the explicit fulfillment.write operation requirement. GPT retained the requirement but registered a permissive assertion policy. The fixture supplies a fixed identity. These durability results cannot establish authorization behavior under other identities.

## Observer correction

The [original grade](run/grade.json) passed the ordinary control. The evaluator then failed to start the hidden host before the first admission interruption. Its single-registration assertion encountered multiple process-host registrations. This was a setup failure. The [submitted tests](run/tests.json) ran independently.

[Issue #195](https://github.com/cohesivesystems/cohesive-evals/issues/195) tracks the [observer change](observer.patch). The hidden host now decorates the last unkeyed process-host factory in place, preserving its lifetime and earlier registrations. The observer still requires a factory. Both frozen submissions were regraded using the corrected observer. Neither author received another turn.

## Controls

The [Claude dispatch](run/dispatch.json) differs from the [GPT dispatch](../test-contract-01/run/dispatch.json) only in model and controller. Both use the same task, starting files, offline feed, PostgreSQL dump, scheduler, fixed SDK, evaluator-owned observer and recovery test contract. Each has 45 minutes or 100,000 uncached input plus output tokens. Tokenizers, system instructions, tool protocols and provider cache behavior differ. The comparison measures these two configurations together.

[Claude Code](../../../../cohesive_evals/harness/claude.py) runs in an empty host directory with restricted mode, built-in tools disabled and a strict MCP configuration. A single [stdio tool](../../../../cohesive_evals/harness/claude_shell.py) sends shell input to the offline Linux participant container. Each command starts in /work, has a 120-second deadline and returns the last 24,000 bytes. There is no semantic MCP service. Authentication stays on the host.

The controller counts a response once at message stop. New input, cache writes and output are charged. Cache reads contribute to the total context count only. A normal completion must reconcile with the final CLI report. The controller interrupts on the first usage update at or above the limit. An interrupted session has no final provider total. Archived events retain normalized counters and command outcomes without model text, shell content or account information. Provider failures are ineligible for grading.

## Reproduction

Use the [matched prerequisites](../matched-01), Claude Code 2.1.346 signed in on the host, Python 3.13 and uv. Prime the optional MCP package cache once. The author command consumes a fresh model turn. Grading an existing output needs no model call. Run from full-stack/driver with the repository root on PYTHONPATH.

```sh
uv run --no-project --python python3.13 --with mcp==1.30.0 python -c 'import mcp'
out=/tmp/new-claude-durability
set -- cohesive claude "$out" --package-guides --service-retention --observer --fixed-core
python3.13 matched_durability.py "$@"
python3.13 matched_durability.py "$@" --grade-to "$out/evidence"
python3.13 -m unittest test_claude_author test_matched_durability
```
