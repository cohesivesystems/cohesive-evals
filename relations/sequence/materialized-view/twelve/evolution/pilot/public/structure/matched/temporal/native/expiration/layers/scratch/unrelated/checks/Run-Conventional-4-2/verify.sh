#!/bin/sh
set -eu
cd /work
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
for stage in 21 22; do
  dir="$tmp/s$stage"
  mkdir "$dir"
  cp project/* Contract.cs "s$stage/Search.cs" checks/Program.cs "$dir/"
  dotnet build "$dir/Search.csproj" -p:OutputType=Exe -o "$dir/out" >&2
  dotnet "$dir/out/Search.dll" "$stage" > "$tmp/$stage.json"
done
dotnet "$tmp/s22/out/Search.dll" combine "$tmp/21.json" "$tmp/22.json"
