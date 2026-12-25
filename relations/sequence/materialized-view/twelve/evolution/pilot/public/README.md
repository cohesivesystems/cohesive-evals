# Public-plan starter preflight

New Load Search packets use the [relationship guide](structure/matched/SDK.md) selected in the [controlled comparison](structure/matched/paths/README.md). Use [apply_guide](structure/matched/baseline.py) when preparing new author or review workspaces. The [read-only comprehension comparison](structure/matched/review/README.md) is the first study with this default. The instructions below reproduce the historical public-plan inputs with their original hashes.

See the [completed comparison](FINDINGS.md) for authoring outcomes.

Use the [current qualification](../../qualified-current.json) and the retained stage 10 preview inputs. This is a local preparation step. It makes no model calls and creates no author scores.

Start in the twelve directory with the [pilot driver environment](../README.md#local-reproduction). Use a new local run directory. `PREVIEW` is the sealed stage 10 preview run directory and `MATRIX` is the complete trusted reference qualification output for the public starter.

```sh
export PYTHONPATH="$PWD/evolution/pilot:$PYTHONPATH:$PWD/evolution"
python3.13 evolution/pilot/public/prepare.py "$PREVIEW/locked" "$MATRIX" "$RUN/locked"
```

[Preparation](prepare.py) checks the sealed feeds, reuses the stage 10 guide throughout and takes the preceding qualified solution as each reviewed starter. It rejects drift in the original prompts, conventional starters and other participant files. It builds all 14 trusted solutions in offline containers, then runs a [separate application](Preview.cs.txt) against each trusted Cohesive assembly from stage 7 through stage 14. The application verifies the document plan, pair routing when applicable, and the separate route plan at stage 14. Keep this check outside the participant workspace and scorer. Never run author submissions on the host.

For disconnected grader calibration, stage copies of the original driver files privately so their relative manifest and qualification paths refer to this run. Keep the repository’s archived pilot files intact.

```sh
mkdir -p "$RUN/twelve/evolution/pilot" "$RUN/twelve/scorer"
cp evolution/pilot/{freeze,turn,evaluate}.py "$RUN/twelve/evolution/pilot/"
cp "$RUN/locked/manifest.json" "$RUN/twelve/evolution/pilot/"
cp evolution/qualified-current.json "$RUN/twelve/evolution/qualified.json"
cp evolution/{SchemaChanges.cs,obligations.md,requirements.md} "$RUN/twelve/evolution/"
cp -R evolution/scorer "$RUN/twelve/evolution/"
cp scorer/Schema.cs "$RUN/twelve/scorer/"
cd "$RUN/twelve"
python3.13 evolution/pilot/evaluate.py "$RUN/locked" "$MATRIX" "$RUN/live" "$RUN/calibration" --calibrate
```

Each calibration uses a trusted current-stage solution and the participant’s actual package feed. Check the complete verdict prefix against the reference matrix and require fresh-process readback. The 14 reviewed starters can be prepared in advance. The other starts depend on the previous model submission in the same chain. The planned comparison has 52 sessions with four shared stage 8 starts.

For the optional sensitivity analysis, set `B` to the private run directory with the original `locked`, `live` and `grades` folders and `M` to the qualification output. Use the staged controller directory first on PYTHONPATH. Run [sensitivity.py](sensitivity.py) from the staged twelve directory. It adds controls to the trusted observer project and replays only unsupported submissions in isolated containers. The saved scores stay separate.
