#!/bin/sh
set -eu
cd /work
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
for stage in 21 22; do
  dir="$tmp/s$stage"
  mkdir "$dir"
  cp project/* "$dir/"
  cp Contract.cs "s$stage/Search.cs" checks/Program.cs "$dir/"
  sed -i 's/<TargetFramework>/<OutputType>Exe<\/OutputType><TargetFramework>/' "$dir/Search.csproj"
  dotnet build "$dir/Search.csproj" -o "$dir/out" >&2
  dotnet "$dir/out/Search.dll" "$stage" > "$tmp/result$stage"
done
printf '{"names":%s,"future":%s,"owners":%s,"refresh":%s}\n' "$(sed -n '1p' "$tmp/result21")" "$(sed -n '1p' "$tmp/result22")" "$(sed -n '2p' "$tmp/result21")" "$(sed -n '2p' "$tmp/result22")"
