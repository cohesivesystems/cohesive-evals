set -eu
# The author gets only the v6 transitive SDK examples. The solutions never enter this build.
mkdir -p "$output/sdk/Examples/Shared" "$output/starter/lean-rust/Examples"
cp -R "$lean/Cohesive" "$lean/lakefile.toml" "$lean/lean-toolchain" "$output/sdk/"
cp "$lean/Examples/Benchmark.lean" "$lean/Examples/Availability.lean" "$output/sdk/Examples/"
for file in InventoryItem Order OrderStatus Reservation Store StockEvents LocalInfra; do
    cp "$lean/Examples/Shared/$file.lean" "$output/sdk/Examples/Shared/"
done
cp "$base/lean-rust/Parent.lean" "$output/starter/lean-rust/Examples/EvalOrder.lean"
cp "$base/lean-rust/Shipping.lean" "$output/starter/lean-rust/"
docker run --rm --network none --user "$(id -u):$(id -g)" --read-only --tmpfs /tmp:exec,mode=1777 \
    -v "$output/sdk:/sdk" -v "$output/toolchain:/lean:ro" -w /sdk -e HOME=/tmp \
    "$image" sh -ec 'export PATH=/lean/bin:$PATH; lake build Examples.Shared.LocalInfra'
