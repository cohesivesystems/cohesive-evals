# Shipping with a declared HTTP API

[Http.lean](Http.lean) extends the [partial-release application](../lean-rust/README.md)
with eight routes. The [pinned SDK](https://github.com/cohesivesystems/cohesive/tree/63a812b365f0948f492720e2ae33820d909e4b5d)
already supplies order creation, order and stock reads, and submission.
[http.patch](http.patch) adds the shipping declarations to that application,
revises its targets and maps the additional cancelled outcome on submit.

```lean
.action "hold" "/orders/{id}/hold" changeHold (.fixed row{ held := true })
  shippingCodes shippingState .code,
.action "ship" "/orders/{id}/ship" shipOrder .json
  (respond { shipped => 200, invalid => 400, held => 409, notShippable => 409 })
  shippingState .problem
```

Hold and release supply opposite values to one typed command. Ship and
release-quantity take their input from JSON. On success the declared query
projects the committed snapshot. The Rust host needs no shipping paths,
quantity DTO, outcome suffix tests or hand-built order responses. The
[builder](fixture.py) excludes the previous HTTP adapter from both patches
and checks that the SDK entry point stays byte-identical. Seed loading and
the offline command driver still use the existing Rust fixture changes.

## What is qualified

The [shipping run](evidence/shipping.json) retains 130 offline paths with
450 decisions, 20 lifecycle route checks, 33 assertions across a process
restart and 468 public HTTP transitions over 26 reachable states. The
state and status trace digest matches the previous host. The extra binding
probes distinguish failure before execution from a rejected decision.
Malformed JSON returns 400. A string in the integer quantity field now
returns a structured 422 at `/quantity` where the old Rust decoder returned
400. A nonpositive integer reaches the transition, returns its authored
400 and leaves a receipt. A fixed request rejects a caller-supplied body.

The [recovery run](evidence/recovery.json) exercises the same deployment
with the existing durability verifier. [The evidence comparison](test_evidence.py)
checks both reports against the prior fixture, including the complete G0
observation digest, [inventory results](evidence/invariants.json), interruption
points, capacity and deliberately broken controls.

The first public suite accepted a 404 for the offline-only seed path.
Full observation comparison caught a JSON body where both reference
adapters returned an empty response. The pinned SDK preserves the empty
404 and the original comparison remains intact.

This development check uses fresh PostgreSQL databases. It leaves the
[original migration](../lean-rust/migrate.sql) and its two exact application
pins unchanged. It makes no claim about upgrading a live store to this
new pin or about a new evolution score. The queue and composite read views
remain host adapters. Changing the shared preparation script invalidates
cached builds, so rebuild before rerunning an older fixture.

## Reproduce

Use the [qualification prerequisites](../../../durability/lean-rust/README.md)
and a Cohesive checkout containing `63a812b365f0948f492720e2ae33820d909e4b5d`.
From the evals root, choose fresh build and run directories.

```sh
export PYTHONPATH="$PWD" CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
case_dir=cross-layer/order-fulfillment
api=$case_dir/full-stack/partial-release/lean-http
build=$case_dir/artifacts/http-final
run=$case_dir/artifacts/http-verified
python3.13 -B "$api/fixture.py" /path/to/cohesive "$build"
python3.13 -B "$api/verify_http.py" "$build" "$run"
python3.13 -B "$api/test_evidence.py"
```

The last command checks the committed reports. To refresh them after a
successful run, copy `shipping/report.json`, `recovery/report.json` and
`recovery/regression/invariants.json` from the run directory into
`evidence/` as `shipping.json`, `recovery.json` and `invariants.json`,
then run the comparison again. Keep the full logs and executables local.
