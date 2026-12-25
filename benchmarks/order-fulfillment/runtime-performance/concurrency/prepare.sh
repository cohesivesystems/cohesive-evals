#!/usr/bin/env bash
# Stage an immutable runtime from a local Git object database. Never edit the checkout.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
revision=01ded3a067ff43d2459bedd7f8170696aa344db9
mkdir "$2"
out=$(cd "$2" && pwd)
git -C "$1" archive "$revision" lean rust | tar -x -C "$out"
printf '%s\n' "$revision" > "$out/revision"
cd "$out/rust"
export CARGO_TARGET_DIR="$out/target"
cargo build --locked --release --features databases --bin cohesive
cd "$out/lean"
for mode in optimistic serialized; do
    entry="Examples/ReserveBenchmark.lean"
    cp "$here/Reserve.lean" "$entry"
    printf '\ndef main : IO Unit := (reservationBenchmark .%s).exportVerified\n' "$mode" >> "$entry"
    "$out/target/release/cohesive" deployment "$entry" "$out/$mode.cohesive"
done

cd "$out/rust"
cp "$here/reserve.rs" examples/reserve.rs
cargo build --locked --release --features databases --example reserve
