#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
tmp=$(mktemp -d /tmp/search-verify.XXXXXX)
trap 'rm -rf "$tmp"' EXIT HUP INT TERM
export DOTNET_CLI_HOME="$tmp/home"
export NUGET_PACKAGES="$tmp/packages"
export DOTNET_NOLOGO=1
for stage in 21 22; do
    dir="$tmp/s$stage"
    mkdir -p "$dir"
    cp "$root/project/"* "$dir/"
    cp "$root/Contract.cs" "$root/s$stage/Search.cs" "$root/checks/Program.cs" "$dir/"
    dotnet build "$dir/Search.csproj" -p:OutputType=Exe -p:DefineConstants=STAGE$stage -o "$dir/out" >&2
    dotnet "$dir/out/Search.dll" > "$tmp/result$stage.json"
done
printf '{"names":%s,"future":%s,"owners":%s,"refresh":%s}\n' \
    "$(sed -n '1p' "$tmp/result21.json")" "$(sed -n '1p' "$tmp/result22.json")" \
    "$(sed -n '2p' "$tmp/result21.json")" "$(sed -n '2p' "$tmp/result22.json")"
