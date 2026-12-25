#!/bin/sh
set -eu
cd /work
build=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$build"' EXIT
for stage in 21 22; do
  dir="$build/s$stage"
  mkdir -p "$dir"
  cp project/Search.csproj project/packages.lock.json "$dir/"
  cp Contract.cs "s$stage/Search.cs" checks/Program.cs "$dir/"
  sed -i 's/<TargetFramework>/<OutputType>Exe<\/OutputType><TargetFramework>/' "$dir/Search.csproj"
  dotnet build "$dir/Search.csproj" --nologo >&2
  if [ "$stage" = 21 ]; then
    dotnet "$dir/bin/Debug/net10.0/Search.dll" "$stage" > "$build/result21.json"
  else
    dotnet "$dir/bin/Debug/net10.0/Search.dll" "$stage" "$build/result21.json"
  fi
done
