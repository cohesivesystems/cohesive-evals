#!/bin/bash
# Arguments are the reading packets, implementation packets, local SDK feed and fresh build directory.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
bash "$here/../inspection/generate.sh" "$@"
for trial in 1 2 3 4; do
    project="$4/Cohesive-$trial-1"
    cp "$here/Annotate.cs.txt" "$project/Program.cs"
    cat > "$project/Directory.Build.targets" <<'XML'
<Project>
  <ItemGroup>
    <Reference Include="$(MSBuildSDKsPath)/../Roslyn/bincore/Microsoft.CodeAnalysis*.dll" />
  </ItemGroup>
</Project>
XML
    dotnet build "$project/Search.csproj" -c Release --no-restore > "$project/annotation.log"
    dotnet "$project/bin/Release/net10.0/Search.dll" "$project/Search.cs" "$project/Annotated.txt"
done
