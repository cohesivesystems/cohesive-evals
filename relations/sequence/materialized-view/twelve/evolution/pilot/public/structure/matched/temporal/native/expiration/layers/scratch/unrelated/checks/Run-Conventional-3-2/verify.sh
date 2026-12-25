#!/bin/sh
set -eu
cd /work
build=$(mktemp -d /tmp/search-verify.XXXXXX)
trap 'rm -rf "$build"' EXIT
for stage in 21 22; do
  mkdir "$build/$stage"
  cp project/*.cs project/Search.csproj project/packages.lock.json Contract.cs "s$stage/Search.cs" checks/Program.cs "$build/$stage/"
  sed -i 's/<TargetFramework>/<OutputType>Exe<\/OutputType><TargetFramework>/' "$build/$stage/Search.csproj"
  dotnet build "$build/$stage/Search.csproj" --nologo >&2
  dotnet "$build/$stage/bin/Debug/net10.0/Search.dll" "$stage" > "$build/$stage.json"
done
# Each application emits a compact JSON object with the same two fields.
# Rename the second object's fields and join the objects.
a=$(cat "$build/21.json")
b=$(sed 's/^{"names":/{"future":/;s/,"owners":/,"refresh":/' "$build/22.json")
printf '%s,%s\n' "${a%\}}" "${b#\{}"
