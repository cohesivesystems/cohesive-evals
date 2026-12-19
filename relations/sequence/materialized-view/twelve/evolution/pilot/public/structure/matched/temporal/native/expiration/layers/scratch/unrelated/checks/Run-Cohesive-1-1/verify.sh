#!/bin/sh
set -eu
packet=$(CDPATH='' cd "$(dirname "$0")/.." && pwd)
scratch=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$scratch"' EXIT HUP INT TERM
for stage in 21 22; do
    dir="$scratch/s$stage"
    mkdir -p "$dir"
    cp "$packet/project/Search.csproj" "$packet/project/packages.lock.json" "$dir/"
    cp "$packet/Contract.cs" "$packet/s$stage/Search.cs" "$packet/checks/Program.cs" "$dir/"
    define=""
    if [ "$stage" = 22 ]; then define=STAGE22; fi
    dotnet build "$dir/Search.csproj" -p:OutputType=Exe -p:DefineConstants="$define" --nologo >&2
    dotnet "$dir/bin/Debug/net10.0/Search.dll" > "$scratch/$stage.json"
done
{
    IFS= read -r names
    IFS= read -r owners
} < "$scratch/21.json"
{
    IFS= read -r future
    IFS= read -r refresh
} < "$scratch/22.json"
printf '{"names":%s,"future":%s,"owners":%s,"refresh":%s}\n' "$names" "$future" "$owners" "$refresh"
