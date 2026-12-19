#!/bin/sh
set -eu
cd /work
scratch=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$scratch"' EXIT
export DOTNET_CLI_HOME="$scratch"
export NUGET_PACKAGES="$scratch/packages"
export DOTNET_NOLOGO=1
for stage in 21 22; do
  dir="$scratch/s$stage"
  mkdir -p "$dir"
  cp project/Search.csproj project/packages.lock.json "$dir/"
  cp Contract.cs "s$stage/Search.cs" checks/Program.cs "$dir/"
  dotnet build "$dir/Search.csproj" -p:OutputType=Exe -p:DefineConstants="STAGE$stage" >&2
  dotnet "$dir/bin/Debug/net10.0/Search.dll" > "$scratch/result$stage.json"
done
cat "$scratch/result21.json" "$scratch/result22.json"
