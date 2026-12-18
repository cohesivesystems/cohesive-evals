#!/bin/sh
set -eu
cd /work
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
for stage in 21 22; do
  mkdir "$tmp/$stage"
  cp project/* "$tmp/$stage/"
  cp Contract.cs "s$stage/Search.cs" checks/Program.cs "$tmp/$stage/"
  dotnet build "$tmp/$stage/Search.csproj" -p:OutputType=Exe -p:DefineConstants=STAGE$stage >&2
  dotnet "$tmp/$stage/bin/Debug/net10.0/Search.dll" > "$tmp/$stage.json"
done
dotnet "$tmp/22/bin/Debug/net10.0/Search.dll" "$tmp/21.json" "$tmp/22.json"
