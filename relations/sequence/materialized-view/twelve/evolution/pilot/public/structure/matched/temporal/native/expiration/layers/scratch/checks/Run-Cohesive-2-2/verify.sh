#!/bin/sh
set -eu
cd /work
build=$(mktemp -d /tmp/search-check.XXXXXX)
trap 'rm -rf "$build"' EXIT
for stage in 21 22; do
  dir="$build/s$stage"
  mkdir "$dir"
  cp project/Search.csproj project/packages.lock.json "$dir/"
  cp Contract.cs "s$stage/Search.cs" checks/Program.cs "$dir/"
  dotnet build "$dir/Search.csproj" -p:OutputType=Exe -p:DefineConstants=STAGE$stage --nologo -v quiet >&2
  dotnet "$dir/bin/Debug/net10.0/Search.dll" > "$build/result$stage.json"
done
mkdir "$build/merge"
cp checks/Merge.cs "$build/merge/Program.cs"
cat > "$build/merge/Merge.csproj" <<'PROJECT'
<Project Sdk="Microsoft.NET.Sdk">
<PropertyGroup><TargetFramework>net10.0</TargetFramework><OutputType>Exe</OutputType><ImplicitUsings>enable</ImplicitUsings><RestoreSources>/feed</RestoreSources><NuGetAudit>false</NuGetAudit></PropertyGroup>
</Project>
PROJECT
dotnet build "$build/merge/Merge.csproj" --nologo -v quiet >&2
dotnet "$build/merge/bin/Debug/net10.0/Merge.dll" "$build"
