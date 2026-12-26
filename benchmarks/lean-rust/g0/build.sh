#!/bin/sh
# Run in the editable application root. Only the deployment goes to stdout.
set -eu
export LEAN_PATH="/sdk:$PWD" PATH="/sdk/bin:$PATH"
export LD_LIBRARY_PATH=/sdk/lib/aarch64-linux-gnu
for module in Shared/OrderStatus Shared/Order Shared/InventoryItem Shared/Store \
              Shared/StockEvents Shared/Reservation Availability Benchmark Shared/LocalInfra
do
  lean -o "G0/$module.olean" "G0/$module.lean" >&2
done
exec lean --run G0/BenchmarkDeployment.lean
