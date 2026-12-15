#!/bin/sh
# Build from the pinned native durability lock in a fresh scratch directory.
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
container=
cleanup() {
  if [ -n "$container" ]; then docker stop -t 1 "$container" >/dev/null; fi
  rm -rf "$work"
}
trap cleanup EXIT
cp ./*.mjs ../../durability/typescript/native/alchemy/package*.json ../../conditions/alchemy/tsconfig.json "$work/"
mkdir "$work/src"
# Both adapters need three units to distinguish the order of two shipments.
grep -q 'held: false, remaining: 1' ../../conditions/alchemy/src/order.ts
sed 's/held: false, remaining: 1/held: false, remaining: 3/' ../../conditions/alchemy/src/order.ts > "$work/src/order.ts"
cd "$work"
# A later deployment records units explicitly. Historical events omit this field.
sed -e 's/Domain.Event("Shipped", { quantity: Schema.Int })/Domain.Event("Shipped", { quantity: Schema.Int, unit: Schema.optional(Schema.String) })/' -e 's/new Shipped({ quantity })/new Shipped({ quantity, unit: "each" })/' src/order.ts > src/order-v2.ts
npm ci --prefer-offline --ignore-scripts --no-audit
npm run build
container=$(docker run --rm -d -e POSTGRES_PASSWORD=fixture-only -p 127.0.0.1::5432 postgres:16-alpine)
port=$(docker port "$container" 5432 | cut -d: -f2)
for attempt in $(seq 1 30); do
  if docker exec "$container" pg_isready -h 127.0.0.1 -U postgres -q; then break; fi
  sleep 1
done
for adapter in raw native; do
  docker exec "$container" createdb -U postgres "$adapter"
  CLUSTER_DATABASE_URL="postgres://postgres:fixture-only@127.0.0.1:$port/$adapter" \
    node --test --test-name-pattern="^$adapter$" check.mjs
done
