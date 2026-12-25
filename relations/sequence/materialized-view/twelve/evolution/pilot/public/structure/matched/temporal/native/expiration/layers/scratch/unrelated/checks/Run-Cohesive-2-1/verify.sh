#!/bin/sh
set -eu
cd /work
temp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$temp"' EXIT
for stage in 21 22; do
    dir="$temp/s$stage"
    mkdir -p "$dir"
    cp project/Search.csproj project/packages.lock.json "$dir/"
    cp Contract.cs "s$stage/Search.cs" checks/Program.cs "$dir/"
    flag=
    if [ "$stage" = 22 ]; then flag=FUTURE; fi
    dotnet build "$dir/Search.csproj" -p:OutputType=Exe -p:DefineConstants="$flag" >&2
    dotnet "$dir/bin/Debug/net10.0/Search.dll" > "$temp/result$stage"
done
a=$(cat "$temp/result21")
b=$(cat "$temp/result22")
names=$(printf '%s' "$a" | sed 's/^{"names"://;s/,"owners":.*$//')
future=$(printf '%s' "$b" | sed 's/^{"names"://;s/,"owners":.*$//')
owners=$(printf '%s' "$a" | sed 's/^.*,"owners"://;s/}$//')
refresh=$(printf '%s' "$b" | sed 's/^.*,"owners"://;s/}$//')
printf '{"names":%s,"future":%s,"owners":%s,"refresh":%s}\n' "$names" "$future" "$owners" "$refresh"
