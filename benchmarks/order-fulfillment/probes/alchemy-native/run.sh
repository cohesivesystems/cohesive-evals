#!/bin/sh
# Build from the pinned native durability lock in a fresh scratch directory.
set -eu
cd "$(dirname "$0")"
probe=$PWD
unset COMPACT_BINARY
case "${SUBSCRIBER_START:-early}" in early|late) ;; *) echo "Expected early or late" >&2; exit 1 ;; esac
case "${COMPACT_PUBLISH:-debug}" in debug|release|r2r|aot) ;; *) echo "Unknown compact publish mode" >&2; exit 1 ;; esac
for adapter in ${ADAPTERS:-raw native}; do
  case "$adapter" in raw|native|cohesive|cohesive-compact|conventional|conventional-typescript|effect) ;; *) echo "Unknown adapter $adapter" >&2; exit 1 ;; esac
done
work=$(mktemp -d)
container=
cleanup() {
  if [ -n "$container" ]; then docker stop -t 1 "$container" >/dev/null; fi
  rm -rf "$work"
}
trap cleanup EXIT
cp ./*.mjs ../../durability/typescript/native/alchemy/package*.json ../../conditions/alchemy/tsconfig.json "$work/"
mkdir "$work/src"
cp ../../conditions/effect/src/order.ts "$work/src/effect.ts"
cp ../../conditions/conventional-typescript/src/order.ts "$work/src/conventional-typescript.ts"
# Both Alchemy adapters need three units to distinguish the order of two shipments.
grep -q 'held: false, remaining: 1' ../../conditions/alchemy/src/order.ts
sed 's/held: false, remaining: 1/held: false, remaining: 3/' ../../conditions/alchemy/src/order.ts > "$work/src/order.ts"
cd "$work"
# A later deployment records units explicitly. Historical events omit this field.
sed -e 's/Domain.Event("Shipped", { quantity: Schema.Int })/Domain.Event("Shipped", { quantity: Schema.Int, unit: Schema.optional(Schema.String) })/' -e 's/new Shipped({ quantity })/new Shipped({ quantity, unit: "each" })/' src/order.ts > src/order-v2.ts
npm ci --prefer-offline --ignore-scripts --no-audit
npm run build
if [ "${UPSTREAM:-0}" = 1 ]; then sh "$probe/upstream.sh"; fi
for adapter in ${ADAPTERS:-raw native}; do
  case "$adapter" in
    cohesive) feed=${COHESIVE_FEED:?Set COHESIVE_FEED to the dc49608f SDK folder} ;;
    cohesive-compact) feed=${COMPACT_FEED:?Set COMPACT_FEED to the 5e0d8be7 SDK folder} ;;
    conventional) feed= ;;
    *) continue ;;
  esac
  mkdir "$adapter"
  cp "$probe/$adapter"/*.cs* "$adapter/"
  set -- --source https://api.nuget.org/v3/index.json
  if [ -n "$feed" ]; then set -- "$@" --source "$feed"; fi
  if [ "$adapter" = cohesive-compact ] && [ "${COMPACT_PUBLISH:-debug}" != debug ]; then
    rid=$(dotnet --info | awk '$1 == "RID:" {print $2; exit}')
    r2r=false
    aot=false
    case "$COMPACT_PUBLISH" in r2r) r2r=true ;; aot) aot=true ;; esac
    dotnet publish "$adapter" -c Release -r "${COMPACT_RID:-$rid}" --self-contained true \
      -o "$work/published" -p:PublishReadyToRun="$r2r" -p:PublishAot="$aot" "$@"
    export COMPACT_BINARY="$work/published/Shipping"
  else
    dotnet restore "$adapter" "$@"
    dotnet build "$adapter" --no-restore
  fi
done
container=$(docker run --rm -d -e POSTGRES_PASSWORD=fixture-only -p 127.0.0.1::5432 postgres:16-alpine)
port=$(docker port "$container" 5432 | cut -d: -f2)
for attempt in $(seq 1 30); do
  if docker exec "$container" pg_isready -h 127.0.0.1 -U postgres -q; then break; fi
  sleep 1
done
for adapter in ${ADAPTERS:-raw native}; do
  docker exec "$container" createdb -U postgres "$adapter"
  CLUSTER_DATABASE_URL="postgres://postgres:fixture-only@127.0.0.1:$port/$adapter" \
    node --test --test-name-pattern="^$adapter$" check.mjs
done
