#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
for stage in 21 22; do
    dir="$tmp/s$stage"
    mkdir -p "$dir"
    cp "$root/project/Search.csproj" "$root/project/packages.lock.json" "$dir/"
    cp "$root/checks/Program.cs" "$root/Contract.cs" "$root/s$stage/Search.cs" "$dir/"
    dotnet run --project "$dir/Search.csproj" --property:OutputType=Exe -- "$stage" > "$tmp/result$stage"
done
a=$(tail -n 1 "$tmp/result21")
b=$(tail -n 1 "$tmp/result22")
names=$(printf '%s' "$a" | sed 's/^{"names":\(.*\),"owners":.*$/\1/')
owners=$(printf '%s' "$a" | sed 's/^.*,"owners":\(.*\)}$/\1/')
future=$(printf '%s' "$b" | sed 's/^{"names":\(.*\),"owners":.*$/\1/')
refresh=$(printf '%s' "$b" | sed 's/^.*,"owners":\(.*\)}$/\1/')
printf '{"names":%s,"future":%s,"owners":%s,"refresh":%s}\n' "$names" "$future" "$owners" "$refresh"
