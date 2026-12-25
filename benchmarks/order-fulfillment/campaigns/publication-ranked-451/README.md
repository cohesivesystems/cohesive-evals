# Ranked starter navigation (#451)

Repeat [#441](../publication-checkpoints-441) with discovery hosts built from Cohesive 91ac16b6. The two conditions share new binaries. Standard has no source index. Indexed enables ranked lookup and compact source lines with the same short cue as #441. This estimates the effect of offering the new experience against standard. It cannot separate ranking from excerpts, or give a randomized head-to-head comparison against the old literal tool.

## Archived validation

Use the frozen #441 author requests only for offline replay. The runner extracts arguments and observed pages from completed commands without executing any archived shell command. Both packaged transports must agree and all excerpts must correspond to the indexed starter. Check exact symbols, missing routes and unrelated queries separately.

| Check | Result |
|---|---:|
| Archived queries with results before / after | 5 / 12 → 12 / 12 |
| Previously empty pages recovered | 7 / 7 |
| Earlier nonempty pages retaining all original symbols | 5 / 5 |
| Broad searches with both PUT routes first and the publication on page one | 5 / 5 |
| Exact controls with correct first result | 3 / 3 |
| Negative controls with no results | 3 / 3 |
| Total normalized response bytes before / after | 7,103 → 16,851 |

Five initial keyword queries include repeats. Two other misses needed method and property-type fallback. Responses now include single-line excerpts of at most 160 UTF-16 code units. Ranking uses distinct term hits, direct symbol matches and explicit binding kinds. Routes with slashes stay literal. Keyword pages contain up to six results. These archived requests informed the implementation. They test regressions and do not establish general relevance or model cost savings. Byte totals use compact Python JSON serialization for both versions, without any token conversion.

## Reproduction

Follow the [#441 setup](../publication-checkpoints-441/README.md) using a new ROOT, the same PRIOR (#429) and BINARY, and the private #441 archive as PREVIOUS. Build discovery version 0.1.0-eval.91ac16b6 and write the full SDK commit to ROOT/revision. Add the #441 campaign to PYTHONPATH. From this directory, stage the untouched starter copies and run the local checks.

```sh
RUNNER=../publication-checkpoints-441
python3.13 - "$ROOT" "$PRIOR" <<'PY'
from pathlib import Path
import sys
from controls import ARMS, stage
for condition in ARMS:
    stage(Path(sys.argv[1]), Path(sys.argv[2]), condition)
PY
python3.13 archived.py "$ROOT" "$PREVIOUS"
python3.13 "$RUNNER/controls.py" "$ROOT" "$PRIOR"
python3.13 "$RUNNER/paired_navigation.py" "$ROOT" "$BINARY" prepare
```

Inspect the frozen inputs and reference outcomes. A failed gate blocks scheduling. Use the same order and seed as #441 in a fresh root. The batch command starts ten paid GPT-6.2 Sol sessions in five pairs. The remaining commands perform independent local replays and reconcile usage.

```sh
python3.13 "$RUNNER/paired_navigation.py" "$ROOT" "$BINARY" batch
python3.13 "$RUNNER/evidence.py" "$ROOT" replay 0 1 2 3 4 5 6 7 8 9
python3.13 "$RUNNER/evidence.py" "$ROOT" report
```

Report official correctness, participant replay, checkpoint regressions, paired elapsed time and surrounding token readings to first pass, gross and charged usage, LOC, source reads and navigation adoption. Keep participant work, archived commands, transcripts, snapshots and fixture rows local.

See [the fresh ten-session comparison](results.md).
