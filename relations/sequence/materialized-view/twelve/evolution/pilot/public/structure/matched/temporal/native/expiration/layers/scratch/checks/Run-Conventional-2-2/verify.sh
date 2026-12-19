#!/bin/sh
set -eu
cd /work
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
export DOTNET_CLI_HOME="$tmp" NUGET_PACKAGES="$tmp/packages" DOTNET_NOLOGO=1 DOTNET_CLI_TELEMETRY_OPTOUT=1
for stage in 21 22; do
  dir="$tmp/s$stage"
  mkdir "$dir"
  cp project/* Contract.cs "s$stage/Search.cs" checks/Program.cs "$dir/"
  dotnet build "$dir/Search.csproj" -p:OutputType=Exe -o "$dir/out" >&2
  dotnet "$dir/out/Search.dll" "$stage" > "$tmp/result$stage.json"
done
dotnet "$tmp/s22/out/Search.dll" combine "$tmp/result21.json" "$tmp/result22.json"
