# Shipping with a declared HTTP API

The [checkpoint](../../checkpoint/lean-rust/Http.lean) declares seven shipping
routes. The [partial-release patch](../lean-rust/release.patch) adds the
eighth and revises shipment outcomes. The same
[pinned SDK](https://github.com/cohesivesystems/cohesive/tree/9e391323bb6d3462145fe2eff553fdd58f137d74)
also interprets workflow admission, polling and the order and availability views.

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
[builder](../../../durability/lean-rust/prepare.py) checks the entire pinned
fulfillment host directory. Only the contents of `seed.rs` may change.
The application also supplies an offline command driver outside that directory.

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
compares fresh and upgraded installations of the same build. It checks
the G0 and bounded trace digests from the
[earlier qualification](https://github.com/cohesivesystems/cohesive-evals/tree/92e0ec311e83f97c2ea2411868a419b68d73a4f5/cross-layer/order-fulfillment/full-stack/partial-release/lean-http),
[inventory results](evidence/invariants.json), interruption points, capacity
and deliberately broken controls. The [companion run](../lean-rust/README.md)
covers the offline migration and development score. This check starts with
fresh PostgreSQL databases.

## Reproduce

Use the [qualification prerequisites](../../../durability/lean-rust/README.md)
and a Cohesive checkout containing `9e391323bb6d3462145fe2eff553fdd58f137d74`.
From the evals root, reuse the companion release build for evidence collection.
For an independent run, choose fresh build and run directories.

```sh
export PYTHONPATH="$PWD" CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
case_dir=benchmarks/order-fulfillment
api=$case_dir/tasks/partial-release/lean-http
build=$case_dir/artifacts/http-final
run=$case_dir/artifacts/http-verified
python3.13 -B "$api/../lean-rust/release.py" /path/to/cohesive "$build"
python3.13 -B "$api/verify_http.py" "$build" "$run"
python3.13 -B "$api/test_evidence.py"
```

The last command checks the committed reports. To refresh them after a
successful run, copy `shipping/report.json`, `recovery/report.json` and
`recovery/regression/invariants.json` from the run directory into
`evidence/` as `shipping.json`, `recovery.json` and `invariants.json`,
then run the comparison again with the same release build as the upgrade.
Keep the full logs and executables local.
