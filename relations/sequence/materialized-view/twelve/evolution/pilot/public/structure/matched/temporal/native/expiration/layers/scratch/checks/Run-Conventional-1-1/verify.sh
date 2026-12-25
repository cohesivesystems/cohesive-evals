#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
for stage in 21 22; do
  dir="$tmp/s$stage"
  mkdir "$dir"
  cp "$root"/project/* "$root/Contract.cs" "$root/s$stage/Search.cs" "$root/checks/Program.cs" "$dir/"
  # Turn the supplied library project into an executable, retaining its locked dependencies.
  sed -i 's|<TargetFramework>|<OutputType>Exe</OutputType><TargetFramework>|' "$dir/Search.csproj"
  dotnet build "$dir/Search.csproj" -o "$dir/out" >&2
  dotnet "$dir/out/Search.dll" "$stage" > "$tmp/result$stage"
done
dotnet "$tmp/s22/out/Search.dll" combine "$tmp/result21" "$tmp/result22"
