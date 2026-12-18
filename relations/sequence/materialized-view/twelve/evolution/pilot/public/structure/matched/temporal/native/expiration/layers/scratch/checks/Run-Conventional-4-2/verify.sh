#!/bin/sh
set -eu
cd /work
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
for stage in 21 22; do
  dir="$tmp/$stage"
  mkdir -p "$dir"
  cp project/* "$dir/"
  cp Contract.cs "s$stage/Search.cs" checks/Program.cs "$dir/"
  sed -i 's/<TargetFramework>/<OutputType>Exe<\/OutputType><TargetFramework>/' "$dir/Search.csproj"
  dotnet build "$dir/Search.csproj" --nologo -v quiet >&2
  dotnet "$dir/bin/Debug/net10.0/Search.dll" "$stage" > "$tmp/$stage.json"
done
dotnet "$tmp/22/bin/Debug/net10.0/Search.dll" combine "$tmp/21.json" "$tmp/22.json"
