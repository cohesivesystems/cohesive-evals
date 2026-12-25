#!/bin/sh
set -eu
cd /work
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
for stage in 21 22; do
  mkdir "$tmp/s$stage"
  cp project/Search.csproj project/packages.lock.json "$tmp/s$stage/"
  cp "s$stage/Search.cs" Contract.cs checks/Program.cs "$tmp/s$stage/"
  sed -i 's|<TargetFramework>|<OutputType>Exe</OutputType><TargetFramework>|' "$tmp/s$stage/Search.csproj"
  dotnet build "$tmp/s$stage/Search.csproj" --nologo >&2
  dotnet "$tmp/s$stage/bin/Debug/net10.0/Search.dll" "$stage" > "$tmp/result$stage"
done
dotnet "$tmp/s22/bin/Debug/net10.0/Search.dll" merge "$tmp/result21" "$tmp/result22"
