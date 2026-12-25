#!/bin/sh
set -eu
for stage in 21 22; do
    dir="/tmp/sample$stage"
    mkdir -p "$dir"
    cp "/work/s$stage/Search.cs" /work/Contract.cs /work/support/* "$dir/"
    cp "$1" "$dir/Program.cs"
    if [ "$stage" = 22 ]; then
        sed -i 's|<PropertyGroup>|<PropertyGroup><DefineConstants>STAGE22</DefineConstants>|' "$dir/Search.csproj"
    fi
    echo "Stage $stage"
    dotnet build "$dir/Search.csproj" -c Release --nologo -v:q > "$dir/build.log" || { cat "$dir/build.log"; exit 1; }
    dotnet "$dir/bin/Release/net10.0/Search.dll"
done
