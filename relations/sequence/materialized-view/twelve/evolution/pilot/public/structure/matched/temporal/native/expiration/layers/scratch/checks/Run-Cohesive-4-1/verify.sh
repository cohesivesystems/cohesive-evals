#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
for stage in 21 22; do
    dir="$tmp/s$stage"
    mkdir -p "$dir"
    cp "$root/project/Search.csproj" "$dir/"
    cp "$root/project/packages.lock.json" "$dir/"
    cp "$root/Contract.cs" "$root/s$stage/Search.cs" "$root/checks/Program.cs" "$dir/"
    dotnet build "$dir/Search.csproj" -p:OutputType=Exe -p:DefineConstants=STAGE$stage >&2
    dotnet "$dir/bin/Debug/net10.0/Search.dll" > "$tmp/result$stage.json"
done
dotnet "$tmp/s22/bin/Debug/net10.0/Search.dll" "$tmp/result21.json" "$tmp/result22.json"
