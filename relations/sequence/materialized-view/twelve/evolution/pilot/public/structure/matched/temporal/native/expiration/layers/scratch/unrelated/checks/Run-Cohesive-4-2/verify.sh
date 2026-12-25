#!/bin/sh
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
for stage in 21 22; do
    dir="$tmp/s$stage"
    mkdir -p "$dir"
    cp "$root/project/Search.csproj" "$dir/"
    cp "$root/project/packages.lock.json" "$dir/"
    cp "$root/Contract.cs" "$root/s$stage/Search.cs" "$root/checks/Program.cs" "$dir/"
    define=""
    if [ "$stage" = 22 ]; then define=FUTURE; fi
    dotnet build "$dir/Search.csproj" -o "$dir/out" -p:OutputType=Exe -p:DefineConstants="$define" >&2
    dotnet "$dir/out/Search.dll" > "$tmp/result$stage.json"
done
a=$(cat "$tmp/result21.json")
b=$(cat "$tmp/result22.json")
names=${a#*'"names":'}
names=${names%',"owners":'*}
owners=${a#*'"owners":'}
owners=${owners%\}}
future=${b#*'"names":'}
future=${future%',"owners":'*}
refresh=${b#*'"owners":'}
refresh=${refresh%\}}
printf '{"names":%s,"future":%s,"owners":%s,"refresh":%s}\n' "$names" "$future" "$owners" "$refresh"
