#!/bin/sh
set -eu
cd /work
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
for stage in 21 22; do
  dir="$tmp/s$stage"
  mkdir "$dir"
  cp project/Search.csproj project/packages.lock.json "$dir/"
  cp Contract.cs "s$stage/Search.cs" checks/Program.cs "$dir/"
  dotnet build "$dir/Search.csproj" -o "$dir/out" -p:OutputType=Exe --nologo >&2
  dotnet "$dir/out/Search.dll" "$stage" > "$tmp/result$stage.json"
done
dotnet "$tmp/s22/out/Search.dll" combine "$tmp/result21.json" "$tmp/result22.json"
