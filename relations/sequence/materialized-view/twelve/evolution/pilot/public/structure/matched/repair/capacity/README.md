# Stage 17 repeat · Page capacity

**Qualified for a new matched run.** Both unchanged applications passed all
51 checks and cold readback. All ten seeded variants failed at their original
obligations. These are fixture results. The [original author results](../README.md)
remain separate.

| Application and SDK | 101 distinct customers | 101 loads sharing one customer or referencing an absent one |
|---|---|---|
| Conventional C# | Rejected overflow | Published both views |
| Cohesive 0447e4c8 | Rejected overflow | Published both views |
| Cohesive 33f1f162 | Rejected overflow | Failed on shared customer before the absent case |

The [prior SDK control](control.json) passed the original 50 checks before
failing EV-17-3. The archived [offline reproduction](../Boundary.cs.txt)
also projected 101 loads with a source limit of 100 on the new SDK. The host
must disable pooling and enlistment for the operator connection.

During development a local variable collision prevented scorer compilation.
After renaming the variable, the prior SDK overflow appeared as a runtime
error. The [final check](Capacity.cs.txt) attributes only a reported source
overflow during the two wide backfills to this obligation. Other runtime
errors retain their separate classification. All twelve fixtures and the
prior SDK control ran again with that scorer.

## Reproduction

See the [protocol](protocol.md) and [manifest](manifest.json). Use the parent
study's Python paths, adding the repair directory. PREVIOUS identifies the
original stage 17 run directory with its sealed packets. FEED is the original
offline feed with only the Relations DLL and XML and PostgreSQL DLL replaced
from the Release build of SDK 0447e4c8. RUN is a new local directory.

```sh
python3.13 check_capacity.py
python3.13 capacity_study.py qualify "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 capacity_study.py negative "$MATCHED" "$OLD_FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
cmp "$RUN/negative/control.json" control.json
python3.13 capacity_study.py prepare "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 capacity_study.py validate "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
```

After authorization, use the validate arguments with live, grade and export
in order. Review causal explanations and command traces locally before reporting.
