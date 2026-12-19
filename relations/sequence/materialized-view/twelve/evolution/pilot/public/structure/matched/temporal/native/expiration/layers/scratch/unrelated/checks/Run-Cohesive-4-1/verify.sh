#!/bin/sh
set -eu
cd /work
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
for stage in 21 22; do
  dir="$tmp/s$stage"
  mkdir -p "$dir"
  cp project/Search.csproj project/packages.lock.json "$dir/"
  cp Contract.cs "s$stage/Search.cs" checks/Program.cs "$dir/"
  constants=""
  if [ "$stage" = 22 ]; then constants=FUTURE; fi
  dotnet build "$dir/Search.csproj" -o "$dir/out" -p:OutputType=Exe -p:DefineConstants="$constants" >&2
  dotnet "$dir/out/Search.dll" > "$tmp/$stage.json"
done
a=$(cat "$tmp/21.json")
b=$(cat "$tmp/22.json")
names=$(printf '%s' "$a" | sed 's/^{"names":\(.*\),"owners":.*$/\1/')
owners=$(printf '%s' "$a" | sed 's/^.*,"owners":\(.*\)}$/\1/')
future=$(printf '%s' "$b" | sed 's/^{"names":\(.*\),"owners":.*$/\1/')
refresh=$(printf '%s' "$b" | sed 's/^.*,"owners":\(.*\)}$/\1/')
printf '{"names":%s,"future":%s,"owners":%s,"refresh":%s}\n' "$names" "$future" "$owners" "$refresh"
