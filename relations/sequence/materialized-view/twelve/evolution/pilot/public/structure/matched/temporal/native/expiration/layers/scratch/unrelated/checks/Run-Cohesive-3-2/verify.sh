#!/bin/sh
set -eu
cd /work
scratch=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$scratch"' EXIT
for stage in 21 22; do
  dir="$scratch/s$stage"
  mkdir "$dir"
  cp project/Search.csproj project/packages.lock.json Contract.cs "s$stage/Search.cs" checks/Program.cs "$dir/"
  dotnet build "$dir/Search.csproj" -o "$dir/out" -p:OutputType=Exe -p:DefineConstants=STAGE$stage >&2
  dotnet "$dir/out/Search.dll" > "$scratch/$stage.json"
done
a=$(cat "$scratch/21.json")
b=$(cat "$scratch/22.json")
names=${a#*'"names":'}
names=${names%',"owners":'*}
owners=${a#*'"owners":'}
owners=${owners%?}
future=${b#*'"names":'}
future=${future%',"owners":'*}
refresh=${b#*'"owners":'}
refresh=${refresh%?}
printf '{"names":%s,"future":%s,"owners":%s,"refresh":%s}\n' "$names" "$future" "$owners" "$refresh"
