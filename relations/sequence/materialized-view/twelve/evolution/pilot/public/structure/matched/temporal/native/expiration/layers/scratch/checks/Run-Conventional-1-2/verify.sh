#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
scratch=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$scratch"' EXIT
for stage in 21 22; do
    dir="$scratch/s$stage"
    mkdir -p "$dir"
    cp project/* "$dir/"
    cp "s$stage/Search.cs" Contract.cs checks/Program.cs "$dir/"
    sed -i 's/<TargetFramework>/<OutputType>Exe<\/OutputType><TargetFramework>/' "$dir/Search.csproj"
    dotnet build "$dir/Search.csproj" --nologo >&2
    dotnet "$dir/bin/Debug/net10.0/Search.dll" "$stage" > "$scratch/$stage.json"
done
a=$(cat "$scratch/21.json")
b=$(cat "$scratch/22.json")
names=${a#*'"names":'}
names=${names%,'"owners":'*}
future=${b#*'"names":'}
future=${future%,'"owners":'*}
owners=${a#*'"owners":'}
owners=${owners%\}}
refresh=${b#*'"owners":'}
refresh=${refresh%\}}
printf '{"names":%s,"future":%s,"owners":%s,"refresh":%s}\n' "$names" "$future" "$owners" "$refresh"
