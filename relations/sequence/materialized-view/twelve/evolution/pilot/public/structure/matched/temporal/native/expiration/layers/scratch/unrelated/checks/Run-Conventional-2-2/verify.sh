#!/bin/sh
set -eu
work=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$work"' EXIT
root=$(pwd)
for stage in 21 22; do
  dir="$work/s$stage"
  mkdir "$dir"
  cp project/* "$dir/"
  cp Contract.cs "s$stage/Search.cs" checks/Program.cs "$dir/"
  dotnet build "$dir/Search.csproj" -o "$dir/out" -p:OutputType=Exe --nologo >&2
  if [ "$stage" = 21 ]; then
    dotnet "$dir/out/Search.dll" "$stage" > "$work/21.json"
  else
    dotnet "$dir/out/Search.dll" "$stage" "$work/21.json"
  fi
done
