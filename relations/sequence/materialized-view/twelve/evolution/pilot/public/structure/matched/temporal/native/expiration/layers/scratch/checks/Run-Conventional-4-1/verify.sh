#!/bin/sh
set -eu
cd /work
tmp=$(mktemp -d /tmp/search-verify.XXXXXX)
trap 'rm -rf "$tmp"' EXIT HUP INT TERM
for stage in 21 22; do
    dir="$tmp/s$stage"
    mkdir "$dir"
    cp project/* "$dir/"
    cp "s$stage/Search.cs" Contract.cs checks/Program.cs "$dir/"
    dotnet build "$dir/Search.csproj" -p:OutputType=Exe -p:DefineConstants="STAGE$stage" --nologo >&2
    dotnet "$dir/bin/Debug/net10.0/Search.dll" > "$tmp/result$stage.json"
done
a=$(cat "$tmp/result21.json")
b=$(cat "$tmp/result22.json")
names=$(printf '%s' "$a" | sed 's/^{"names"://;s/,"owners":.*//')
future=$(printf '%s' "$b" | sed 's/^{"names"://;s/,"owners":.*//')
owners=$(printf '%s' "$a" | sed 's/^.*,"owners"://;s/}$//')
refresh=$(printf '%s' "$b" | sed 's/^.*,"owners"://;s/}$//')
printf '{"names":%s,"future":%s,"owners":%s,"refresh":%s}\n' "$names" "$future" "$owners" "$refresh"
