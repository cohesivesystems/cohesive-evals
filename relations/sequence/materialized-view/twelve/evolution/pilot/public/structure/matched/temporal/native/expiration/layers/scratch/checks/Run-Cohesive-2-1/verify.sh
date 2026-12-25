#!/bin/sh
set -eu
root=$(pwd)
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT HUP INT TERM
for stage in 21 22; do
  dir="$tmp/s$stage"
  mkdir "$dir"
  cp "$root/project/"* "$dir/"
  cp "$root/Contract.cs" "$root/s$stage/Search.cs" "$root/checks/Program.cs" "$dir/"
  if [ "$stage" = 22 ]; then flag=FUTURE; else flag=CURRENT; fi
  sed -i "s|<TargetFramework>|<OutputType>Exe</OutputType><DefineConstants>$flag</DefineConstants><TargetFramework>|" "$dir/Search.csproj"
  dotnet build "$dir/Search.csproj" -o "$dir/out" >&2
  dotnet "$dir/out/Search.dll" > "$tmp/$stage.json"
done
a=$(cat "$tmp/21.json")
b=$(cat "$tmp/22.json")
printf '%s,%s\n' "${a%\}}" "${b#\{}"
