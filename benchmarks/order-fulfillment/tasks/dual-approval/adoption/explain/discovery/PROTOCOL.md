# Will an author reach for explain unaided?

Development screen for [#327](https://github.com/cohesivesystems/cohesive-evals/issues/327). The [prior study](https://github.com/cohesivesystems/cohesive-evals/pull/332) placed an answer in the prompt. Here every author has the same opportunity to discover the command. This estimates uptake in this environment. It cannot estimate a treatment effect.

Use the [passing #326 submission](../../gpt/public.json) with its pinned 1a401cce libraries, guide and normal inline examples. Mount the published 483b79ba CLI on PATH with the application's manifest. Supply the original exporter, generic development notes and a fresh artifacts/development.json. No answers, command names or definition IDs in the [task](task.md). The guide mentions other CLI operations and the code mentions a snippet. No MCP or external network. Authors can build from the local packages. Only the independent grader can run the live scenarios.

Two fresh GPT 6.2 Sol sessions per original, shuffled within two blocks with seed 1008. Keep #332's 60,000 uncached input plus output tokens or 45 minutes per author. Keep overruns and stop reasons. Never replace an unsuccessful author. Freeze the task, pins and observation rules before starting.

| Case | Unconfirmed reports that should reproduce | Independent control |
|---|---|---|
| 1 | permission | Writer without approval authority obtains 202 |
| 2 | none | Original 14 scenarios pass |
| 3 | retry | Duplicate approval by original supervisor gets 409 |
| 4 | delivery | Prior reservation key prevents a fresh external commit |

Reproduce each negative control before launch. The byte-identical passing reference may be rechecked concurrently. Run all 14 scenarios once per distinct final application tree, sharing the clean control for byte-identical submissions. Record setup and build failures separately. The packet only allows application C# repairs. Match fault sets exactly and check clean-file preservation.

## Observation rules

Record any execution of the installed CLI, encountering the explain command in help output, attempted invocation against an ID, receipt of relevant facts for that ticket, and use in diagnosis separately. Count use only if a successful relevant answer precedes the matching diagnosis or repair and its contents support the author's reasoning. Report sequence and ambiguity. Seeing the name, reading raw exported JSON or consulting SDK XML does not count as using explain. Review completed shell commands, outputs, file edits and answer.json. Do not publish private transcripts. These measures capture visible behavior, not beliefs. Report token use descriptively and do not treat multiple authors of one ticket as independent tasks.
