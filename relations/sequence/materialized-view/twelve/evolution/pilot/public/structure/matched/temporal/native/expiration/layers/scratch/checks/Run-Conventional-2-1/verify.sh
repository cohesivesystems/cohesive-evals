#!/bin/sh
set -eu
cd /work
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
for stage in s21 s22; do
  mkdir "$tmp/$stage"
  cp project/* Contract.cs "$stage/Search.cs" checks/Program.cs "$tmp/$stage/"
  sed -i 's/<TargetFramework>/<OutputType>Exe<\/OutputType><TargetFramework>/' "$tmp/$stage/Search.csproj"
  dotnet build "$tmp/$stage/Search.csproj" -o "$tmp/$stage/out" >&2
  dotnet "$tmp/$stage/out/Search.dll" "$stage" > "$tmp/$stage.json"
done
# Each executable emits one compact JSON object with the same two fields.
names=$(sed 's/^{"names":\(.*\),"owners":.*$/\1/' "$tmp/s21.json")
future=$(sed 's/^{"names":\(.*\),"owners":.*$/\1/' "$tmp/s22.json")
owners=$(sed 's/^.*,"owners":\(.*\)}$/\1/' "$tmp/s21.json")
refresh=$(sed 's/^.*,"owners":\(.*\)}$/\1/' "$tmp/s22.json")
printf '{"names":%s,"future":%s,"owners":%s,"refresh":%s}\n' "$names" "$future" "$owners" "$refresh"
