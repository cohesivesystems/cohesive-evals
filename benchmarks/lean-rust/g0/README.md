# Standalone Lean/Rust G0 qualification

This is a maintainer check for [SDK #725](https://github.com/cohesivesystems/cohesive/issues/725).
It exercises the [public fulfillment contract](../../order-fulfillment/conditions/cohesive/CONTRACT.md)
without Aspire. It does not score an author, qualify later tasks, or publish a package.

## Reproduce locally

Run from the evals repository root. Set `SDK_REPO` to a clone containing the frozen
commit, `SOLVER` to a Linux arm64 Z3 prefix with the two files pinned in
[stage.py](stage.py), and `E` to a fresh absolute path outside both trees.
The native host needs an offline Cargo cache matching the lockfile. The Linux arm64
Lean 4.36.0 toolchain image below and `postgres:17.10-alpine3.24` must already be local.
The toolchain pin is a local image ID. The original image has an SDK at /sdk,
so **always mask /sdk** before starting any process in it.

```sh
set -eu
export PYTHONPATH="$PWD"
G=benchmarks/lean-rust/g0
revision=0a50552db84a353109c9af1c74f34d54c97faafa
image=sha256:ecd66be05a3e72ae8b1671849b31c940ff2a9b16ac80ff626320b29ee9671380
mkdir -p "$E/private"
git -C "$SDK_REPO" archive "$revision" rust/Cargo.lock rust/Cargo.toml rust/src \
  rust/browser/runtime.ts rust/examples/freight.rs rust/examples/freight_http.rs \
  lean/Cohesive.lean lean/Cohesive lean/lean-toolchain lean/lakefile.toml \
  lean/lake-manifest.json | tar -xf - -C "$E/private"
(cd "$E/private/rust" && cargo build --offline --locked -j 2 --features databases --bin cohesive-runtime)
docker run --rm --pull=never --network none --cpus 2 --read-only --tmpfs /tmp --tmpfs /sdk:ro \
  -v "$E/private/lean:/build" -w /build -e LEAN_NUM_THREADS=2 -e HOME=/tmp \
  --entrypoint /bin/sh "$image" -ec 'lake build Cohesive'
digest=$(python3.13 -B "$G/stage.py" "$SDK_REPO" "$E/private" "$SOLVER" "$E/package")
echo "$digest"
python3.13 -B "$G/qualify.py" "$E/package" "$digest" "$E/run"
```

Retain the printed manifest digest independently. Use the same digest and a fresh
output directory for each replay. Staging trusts the maintainer's clean build.
The digest pins these exact local bytes, including the native debug binary.
It does not attest to the provenance of an arbitrary build directory.

## Boundaries and observations

Only the two read-only subdirectories `package/sdk` and `package/app` go into the
participant build. Never mount the package parent, private build, or eval checkout.
The first contains compiled Lean modules and Z3. The second contains ten editable
G0 modules, the public contract and schemas, and a build script. Staging rehomes
imports and stops the benchmark source before its alternate profiles.
The disconnected non-root container copies this starter into writable temporary
storage. The runner checks the environment, network, mounts, and absence of SDK
sources before compiling. The image is trusted and must stay under operator control.
The runner exercises a known application and a controlled edit. It is not a sandbox
for running arbitrary submitted artifacts on a maintainer machine.

Both builds finish before fixture creation. Only the native host and import process
receive the disposable database URL. The maintainer runs the unchanged visible
suite externally, blocks execution to observe a pending receipt and duplicate,
then restarts the process on the same database. The stock write must persist while
the host-local receipt disappears. This profile makes no durable polling guarantee.

A second database in the same temporary container exercises an external Lean-only
poll route change with the identical Rust binary. A receipt constraint forces a
terminal execution failure. After 1,000 distinct operations, a new identity must
fail while a retry still retrieves the original failure.

Inspect `visible.json`, `live/report.json`, both build and host logs and both framed
deployments. Preflight failures go to `failure.json`. Live failures go to
`live/failure.json` with a named behavioral assertion or setup classification.
Keep these outputs outside version control.
