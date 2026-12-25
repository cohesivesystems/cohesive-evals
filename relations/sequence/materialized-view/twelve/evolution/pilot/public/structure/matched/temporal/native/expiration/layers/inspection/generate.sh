#!/bin/bash
# Compile only the sealed inherited applications against the isolated inspection feed.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
for trial in 1 2 3 4; do
    slot=Cohesive-$trial-1
    project="$4/$slot"
    mkdir -p "$project"
    cp "$1/$slot/work/"{Search,Contract}.cs "$2/$slot/work/packages.lock.json" "$project/"
    cp "$here/Inspect.cs.txt" "$project/Program.cs"
    sed -e "s|/feed|$3|g" -e 's|<PropertyGroup>|<PropertyGroup><OutputType>Exe</OutputType>|' \
        "$2/$slot/work/Search.csproj" > "$project/Search.csproj"
    dotnet build "$project/Search.csproj" -c Release > "$project/build.log"
    dotnet "$project/bin/Release/net10.0/Search.dll" > "$project/Search.plan.txt"
    test -s "$project/Search.plan.txt"
done
