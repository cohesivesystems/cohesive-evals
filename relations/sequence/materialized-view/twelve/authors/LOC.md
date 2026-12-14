# How much application code did the authors leave behind?

The [36-trial comparison](repeated/README.md) gave both Cohesive arms a runnable example. The [new randomized trials](randomized/README.md) vary guide availability on one SDK revision. Keep the cohorts separate when comparing the guide's effect.

## Six-arm comparison

Medians for three authors per model and arm in the 36-trial campaign. All submissions passed the original checks. Each entry under a model gives final code lines, net growth relative to its own starter, and physical lines changed. The [per-trial measurements](repeated-loc.json) also retain token usage.

| Configuration | Starter LOC | GPT final | GPT growth | GPT changed | Claude final | Claude growth | Claude changed |
|---|---:|---:|---:|---:|---:|---:|---:|
| Conventional C# | 162 | 301 | +139 | 292 | 256 | +94 | 206 |
| Cohesive v3 | 41 | 78 | +37 | 48 | 71 | +30 | 34 |
| Cohesive grouped v4 | 41 | 80 | +39 | 52 | 71 | +30 | 34 |
| Conventional TypeScript | 150 | 236 | +86 | 147 | 186 | +36 | 92 |
| Effect | 165 | 230 | +65 | 121 | 200 | +35 | 64 |
| Alchemy Domain | 206 | 273 | +67 | 130 | 238 | +32 | 69 |

Cohesive had the shortest submissions and the smallest median growth for each model, even though both models spent more tokens on each Cohesive arm than on each TypeScript arm. The gap in growth was much smaller for Claude. For example, Claude added a net 30 code lines on Cohesive and 32 on Alchemy. Their starters already differed by 165 lines.

## What the counts cover

- **Final LOC** counts physical code lines in the one editable implementation file using cloc 2.08. It excludes blanks and comment-only lines. It includes imports, inline SQL and any helpers the author kept. The shared contract, example, tests, private worker, libraries and generated build files are outside this measure.
- **Growth** subtracts the same measure on the supplied stage-six starter. A rewrite of equal size has zero growth.
- **Changed lines** adds the inserted and deleted lines from Git's final diff against the starter, including whitespace and comments. Replacing one line counts twice. This misses edits the author later undid.
- **Charged tokens** sum uncached input and output, including any budget overrun. Tool exploration and reading examples can increase this count without changing the application.

LOC estimates how much application code a reader encounters. Languages differ in formatting, abstraction and what libraries hide. A reader may need substantial SDK knowledge to understand a short declaration. The [36-session reader comparison](readers/README.md) tests predictions, dependency tracing and a small change on these frozen implementations.

The earlier [12-trial pilot counts](results-loc.json) use the same method. Both archives retain their original reports. To regenerate size records from the materialized-view directory, use the [controller setup](README.md#reproduce), the offline package cache and cloc 2.08. No live model calls are needed.

```sh
python3.13 twelve/authors/guide_results.py history twelve/authors/results
python3.13 twelve/authors/guide_results.py history twelve/authors/repeated
```
