#!/bin/sh
set -eu
cd /work
temp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$temp"' EXIT HUP INT TERM
for stage in s21 s22; do
    mkdir "$temp/$stage"
    cp project/* "$temp/$stage/"
    cp "$stage/Search.cs" Contract.cs checks/Program.cs "$temp/$stage/"
    if [ "$stage" = s22 ]; then
        define=FUTURE
    else
        define=CURRENT
    fi
    dotnet build "$temp/$stage/Search.csproj" -p:OutputType=Exe -p:DefineConstants="$define" >&2
    dotnet "$temp/$stage/bin/Debug/net10.0/Search.dll" > "$temp/$stage.json"
done
# Each program emits its two arrays as JSON. Rename the proposed fields
# and combine the outer objects, leaving all serialized values intact.
current=$(cat "$temp/s21.json")
future=$(sed 's/^{"names":/{"future":/;s/,"owners":/,"refresh":/' "$temp/s22.json")
printf '%s,%s\n' "${current%\}}" "${future#\{}"
