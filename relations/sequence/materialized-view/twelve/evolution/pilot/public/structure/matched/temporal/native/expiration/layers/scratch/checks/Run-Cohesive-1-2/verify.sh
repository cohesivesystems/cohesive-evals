#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
tmp=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
for stage in 21 22; do
    dir="$tmp/s$stage"
    mkdir -p "$dir"
    cp "$root/project/Search.csproj" "$root/project/packages.lock.json" "$dir/"
    cp "$root/Contract.cs" "$root/s$stage/Search.cs" "$root/checks/Program.cs" "$dir/"
    sed -i 's|<TargetFramework>|<OutputType>Exe</OutputType><TargetFramework>|' "$dir/Search.csproj"
    if [ "$stage" = 22 ]; then
        sed -i 's|<OutputType>|<DefineConstants>STAGE22</DefineConstants><OutputType>|' "$dir/Search.csproj"
    fi
    dotnet build "$dir/Search.csproj" --nologo -o "$dir/out" >&2
    dotnet "$dir/out/Search.dll" > "$tmp/result$stage.json"
done
printf '{"names":%s,"future":%s,"owners":%s,"refresh":%s}\n' \
    "$(sed -n 's/^{"names":\(.*\),"owners":.*}$/\1/p' "$tmp/result21.json")" \
    "$(sed -n 's/^{"names":\(.*\),"owners":.*}$/\1/p' "$tmp/result22.json")" \
    "$(sed -n 's/^.*,"owners":\(.*\)}$/\1/p' "$tmp/result21.json")" \
    "$(sed -n 's/^.*,"owners":\(.*\)}$/\1/p' "$tmp/result22.json")"
