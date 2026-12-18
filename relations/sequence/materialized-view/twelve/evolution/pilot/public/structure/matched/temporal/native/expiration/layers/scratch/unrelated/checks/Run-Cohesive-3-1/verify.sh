#!/bin/sh
set -eu
cd /work
tmp=$(mktemp -d /tmp/search-verify.XXXXXX)
trap 'rm -rf "$tmp"' EXIT HUP INT TERM
for stage in 21 22; do
    dir="$tmp/s$stage"
    mkdir -p "$dir"
    cp project/Search.csproj project/packages.lock.json "$dir/"
    cp Contract.cs "s$stage/Search.cs" checks/Program.cs "$dir/"
    # Keep the original package lock and references. Enable the executable entry point.
    dotnet build "$dir/Search.csproj" -p:OutputType=Exe -p:DefineConstants="STAGE$stage" -o "$dir/out" >&2
    dotnet "$dir/out/Search.dll" > "$tmp/result$stage.json"
done
# Both result files contain a single compact JSON object with identical keys.
a=$(cat "$tmp/result21.json")
b=$(cat "$tmp/result22.json")
names=${a#*'"names":'}
names=${names%%',"owners":'*}
owners=${a#*'"owners":'}
owners=${owners%\}}
future=${b#*'"names":'}
future=${future%%',"owners":'*}
refresh=${b#*'"owners":'}
refresh=${refresh%\}}
printf '{"names":%s,"future":%s,"owners":%s,"refresh":%s}\n' "$names" "$future" "$owners" "$refresh"
