#!/bin/sh
set -eu
cd /work
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
cp project/* "$tmp/"
cp Contract.cs checks/Program.cs "$tmp/"
sed -i 's/<TargetFramework>/<OutputType>Exe<\/OutputType><TargetFramework>/' "$tmp/Search.csproj"
for stage in 21 22; do
  cp "s$stage/Search.cs" "$tmp/Search.cs"
  dotnet build "$tmp/Search.csproj" -o "$tmp/out" >&2
  dotnet "$tmp/out/Search.dll" "$stage" > "$tmp/$stage.json"
done
dotnet "$tmp/out/Search.dll" combine "$tmp/21.json" "$tmp/22.json"
