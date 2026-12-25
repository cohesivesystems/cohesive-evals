#!/bin/sh
# Run from the evals root with a frozen #358 build and a fresh target folder.
set -eu
pinned=$(cd "$1" && pwd)
target=$2
mkdir -p "$target/lean-rust"
target=$(cd "$target" && pwd)
cd "$target"
# No application-specific changes to the SDK archive.
tar xf "$pinned/sdk.tar" rust
cd rust
mkdir -p .cargo
cargo vendor --locked vendor >.cargo/config.toml
docker run --rm --network none -v "$PWD:/src:ro" -w /src -e CARGO_TARGET_DIR=/tmp/target \
    rust@sha256:93ce27a88655056a51dbdd8f5f2d7ddc071c7b0070fb288a37b5a285fc83971e \
    sh -ec 'cargo build --frozen --release --features databases --bin cohesive-runtime -j6 >&2
            cat /tmp/target/release/cohesive-runtime' >"$target/lean-rust/runtime"
chmod +x "$target/lean-rust/runtime"
cp "$pinned/Candidate.cohesive" "$target/lean-rust/"
