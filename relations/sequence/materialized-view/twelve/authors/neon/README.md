# Gemini 4 Neon on the blind diagnosis cases

[Issue #242](https://github.com/cohesivesystems/cohesive-evals/issues/242) extends the [blind benchmark](../blind/README.md) to a third reader. Each model receives the same 18 files across six configurations. Each configuration includes one clean control and two files with two faults each. The four unconfirmed leads, output format, implementation LOC, offline build inputs and database assertions are held fixed.

## Results

**Neon reached the token budget in all 18 sessions.** It submitted one answer, correctly clearing the [clean conventional TypeScript case](3/gemini-conventional.ts) and supplying checks that caught all four isolated faults. The remaining 17 cases have no submitted diagnosis. Counting these as mistaken technical explanations would misrepresent the evidence. The [individual results](results.json) retain the missing answers, budget stops, usage and observed behavior separately.

| Reader | Answers | Exact diagnoses | Repairs | Clean files unchanged | Charged tokens |
|---|---:|---:|---:|---:|---:|
| GPT | 18/18 | 18 | 12/12 | 6/6 | 548,558 |
| Claude | 18/18 | 17 | 11/12 | 6/6 | 230,274 |
| Gemini 4 Neon | 1/18 | 1 | 2/12 | 6/6 | 1,270,047 |

All 18 Neon submissions built. Eight passed the behavioral checks, including all six clean controls. Only two files changed. The [conventional C# submission](1/gemini-csharp.cs) fixed move and rollback. The [conventional TypeScript submission](1/gemini-conventional.ts) fixed order and move. Both passed all checks before any written answer was frozen. The ten remaining defective files were unchanged and reproduced their assigned symptoms.

### Where Neon spent the budget

Medians below are taken independently across three sessions per configuration. LOC measures the supplied implementation. Thinking is part of charged output. Shell output measures bytes returned by the offline tool.

| Configuration | LOC | Uncached input | Thinking | Shell bytes | Charged tokens | Repairs |
|---|---:|---:|---:|---:|---:|---:|
| Conventional C# | 270 | 53,032 | 19,697 | 23,007 | 70,469 | 1/2 |
| Cohesive v3 | 75 | 63,044 | 2,279 | 130,122 | 66,092 | 0/2 |
| Cohesive grouped v4 | 80 | 57,837 | 1,886 | 85,222 | 63,801 | 0/2 |
| Conventional TypeScript | 209 | 48,032 | 18,672 | 13,791 | 68,201 | 1/2 |
| Effect | 232 | 40,630 | 18,221 | 15,093 | 67,928 | 0/2 |
| Alchemy Domain | 245 | 38,661 | 25,197 | 17,287 | 65,089 | 0/2 |

On the exact v3 file where Claude missed ordering, Neon spent 56,870 uncached input and 9,222 output tokens without changing the file or submitting an answer. There is no evidence that Neon made Claude's assumption about ordering. The six Cohesive sessions spent 377,949 of 408,683 charged tokens on input. Smaller application files did not translate to less tool output here. The tool log records byte counts only, so it cannot attribute those reads to particular SDK files.

Neon's 957,182 uncached input tokens and 312,865 output tokens include 283,113 thinking tokens. Another 872,064 input tokens were cached. The first response crossing the limit is retained, resulting in 190,047 tokens above the combined nominal budget. All observations are budget-limited, so the medians cannot estimate the cost to complete these tasks. A useful follow-up would compare two budgets on identical files and measure when the first usable answer appears.

## Method

The [campaign](../gemini_blind.py) takes the GPT slots from the frozen schedule. The default runner is serial. In this run, after the first two sessions started, two independent workers dispatched rounds two and three through the same attempt function. Each round retained its original slot order. The main runner reconciled the frozen submissions in schedule order. Start times and cache availability can differ across runs. It checks all 18 input and prompt hashes before dispatch. Every case opens a fresh conversation with gemini-4-neon through google-genai 3.9.0. A new disconnected container exposes the same bounded shell as Claude. The host holds the key, relays tool results and returns signed response parts to Gemini. The model receives no grader feedback.

The [controller](../gemini_author.py) uses the provider's default thinking settings. It charges prompt tokens less cached input, plus candidate and thinking tokens. The output counter already includes thinking. The budget stops at the first reported crossing of 60,000 charged tokens or 45 minutes. A call that crosses the token budget is counted and any pending shell commands are discarded. Provider failures interrupt the campaign separately from model stops and behavioral failures. Two quota denials occurred before the first response while setting up access. Neither received a model answer or executed a tool.

The campaign uses the [corrected observer](../blind/README.md#reverse-lookup-classification) for every submission and evaluates assertions against the same clean, supplied and isolated traces. Raw model content, API credentials and tool output stay outside the published results. The counters reflect each provider's tokenizer, caching and controller behavior. The comparisons describe these particular sessions and cannot isolate a model effect.

## Reproduction

Follow the [reader setup](../readers/README.md#reproduce) for the pinned controller, Node runtime, SDK feeds, PYTHONPATH and cloc. From relations/sequence/materialized-view, use absolute paths for R, CAL and a fresh scratch directory X. Use a Gemini API project with Neon quota. Set GEMINI_API_KEY on the host or place just the key in ~/.config/cohesive-evals/gemini-api-key with permissions 600. Only the final command below requires a live key and incurs provider usage.

```sh
neon_python() {
  uv run --no-project --python python3.13 --with mcp==1.30.0 --with google-genai==3.9.0 python "$@"
}
neon_python twelve/authors/check_gemini.py
neon_python twelve/authors/gemini_blind.py "$X" "$R" "$CAL" --check
neon_python twelve/authors/gemini_blind.py "$X" "$R" "$CAL"
```

The runner preserves completed submissions on restart. Inspect an interrupted folder before retrying. With all raw grades present, append --offline to the final command to rebuild the evidence without provider calls. The shareable results directory contains implementations and a JSON report linked to the original blind cases by source hash.
