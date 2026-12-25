"""Seal Load Lifecycle packets and launch exactly one bounded turn per scheduled slot."""
import argparse
import asyncio
from pathlib import Path
import random
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TRACK = HERE.parent
sys.path[:0] = [str(TRACK), str(TRACK.parents[1]),
                str(TRACK.parent / "order-fulfillment/tasks/driver")]
from author_database import CONNECTION, POSTGRES_ENV, empty_database
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness import codex, sandbox
from cohesive_evals.harness.budget import CALIBRATION
from qualify import ARMS

NODE = "sha256:c1ecb30aa3ad814216cb7dc0584cef1a35d4aa1c4b2eee65ca686613754a5b8f"
ENV = dict(POSTGRES_ENV, LOAD_DB=CONNECTION, DOTNET_CLI_TELEMETRY_OPTOUT="1",
           DOTNET_NOLOGO="1", DOTNET_CLI_HOME="/tmp/cli", HOME="/tmp")
PROJECT = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework>
    <OutputType>Exe</OutputType>
    <ImplicitUsings>enable</ImplicitUsings>
    <Nullable>enable</Nullable>
    <NuGetAudit>false</NuGetAudit>
    <EnableDefaultCompileItems>false</EnableDefaultCompileItems>
  </PropertyGroup>
  <ItemGroup>
    <Compile Include="Application.cs;Program.cs" />
    <Reference Include="lib/*.dll" />
  </ItemGroup>
</Project>
"""
PROMPT = CALIBRATION.prompt("""Implement Stage 2 in the existing Load Lifecycle application.
Read CONTRACT.md. Preserve the current stack and all existing behaviors. Edit only the
application source named in README.md. The host, protocol and dependencies are fixed.
Make a complete first draft before running verification. Use ./check for your first build.
It records your draft then builds. Use ./run with newline-delimited JSON for your own checks.
You can revise and verify again. Do not change the draft. Leave the final implementation
in place. Briefly summarize changes and checks. Everything is local and offline.""")


def source(arm):
    """Return the only application file eligible for collection."""
    return "Application.cs" if arm in ARMS[:2] else "src/application.ts"


def image(arm):
    """Pin the same compiler image for both conditions in each language."""
    return sandbox.SDK if arm in ARMS[:2] else NODE


def environment():
    """Use only disposable local database credentials and the offline build environment."""
    return [option for k, v in ENV.items() for option in ("-e", f"{k}={v}")]


def schedule():
    """Rotate a seeded permutation so each arm occurs at each position once."""
    order = random.Random(516).sample(list(ARMS), 4)
    return [[f"{i+1}-{arm}" for arm in order[i:] + order[:i]] for i in range(4)]


def stage(folder, qualified, arm):
    """Admit only verified baseline files and their offline runtime dependencies."""
    folder.mkdir(parents=True)
    name = arm.lower().replace("-", "_") + "0"
    base = qualified / name
    inputs = read_json(TRACK / "qualification.json")["conditions"]["arms"][arm]["inputs"][name]
    for path, digest in inputs.items():
        if sha(base / path) != digest:
            raise ValueError(f"Changed qualified input {path}")
    file = source(arm)
    if arm in ARMS[:2]:
        (folder / "Loads.csproj").write_text(PROJECT)
        shutil.copy(base / "Program.cs", folder)
        (folder / "lib").mkdir()
        for dll in (base / "bin/Release/net10.0").glob("*.dll"):
            if dll.name != "Loads.dll":
                shutil.copy(dll, folder / "lib")
        build = "dotnet build -c Release --nologo"
        run = "dotnet bin/Release/net10.0/Loads.dll"
    else:
        (folder / "src").mkdir()
        shutil.copy(base / "src/server.ts", folder / "src")
        shutil.copy(base / "tsconfig.json", folder)
        (folder / "package.json").write_text('{"type":"module"}\n')
        build = ("ln -sfn /opt/preview/node_modules node_modules\n"
                 "node_modules/.bin/tsc --project tsconfig.json")
        run = "node dist/server.js"
    shutil.copy(base / file, folder / file)
    if "RecordDelivery" in (folder / file).read_text():
        raise ValueError("Future operation leaked into starter")
    shutil.copy(TRACK / "contract.md", folder / "CONTRACT.md")
    (folder / "README.md").write_text(f"""Edit only {file}. Run ./check before ./run.
The first ./check copies the submitted source to .draft. All commands are offline.
./run prints ready and accepts one JSON object per line. Close stdin to exit.
The database persists across invocations. Reset clears all records. Observe
returns loads, search and history. D is qualified, U is not. V and W have one class.
Use {{"op":"Qualify","driver":"D","enabled":false}} to revoke D's qualification.
The receipt request uses op RecordDelivery with id, load and units.
Example input for the current application

{{"op":"Reset"}}
{{"op":"Create","load":"A","id":"1","units":10,"start":100,"end":200}}
{{"op":"Assign","load":"A","id":"2","vehicle":"V","driver":"D"}}
{{"op":"Dispatch","load":"A","id":"3"}}
{{"op":"Observe"}}
""")
    for script, body in (("check", f"if [ ! -f .draft ]; then cp {file} .draft; fi\nsha256sum .draft\n{build}"),
                         ("run", f"exec {run}")):
        path = folder / script
        path.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
        path.chmod(0o755)


def manifest(root, binary, shell):
    """Bind the exact packet, images, model, activity budget and shell mounts."""
    return dict(order=schedule(), model=codex.MODEL, seconds=codex.SECONDS,
                limit=CALIBRATION.limit, policy=CALIBRATION.name,
                controller=subprocess.check_output(["codex", "--version"], text=True).strip(),
                binary=sha(binary), tools=sandbox.files(shell),
                images={arm: image(arm) for arm in ARMS},
                starters={arm: sandbox.files(root / arm) for arm in ARMS})


async def turn(root, slot, binary, pins):
    """Refuse duplicate dispatch and collect only ordinary single-link application files."""
    arm = slot.split("-", 1)[1]
    folder = root / slot
    folder.mkdir()
    work = folder / "work"
    shutil.copytree(root / arm, work)
    if sandbox.files(work) != pins["starters"][arm]:
        raise ValueError("Starter changed")
    shell = root / "tools"
    bash = shell / ("bash" if arm in ARMS[:2] else "node-bash")
    extra = environment() + ["-v", f"{bash}:/usr/bin/dash:ro", "-v", f"{shell}/rg:/usr/local/bin/rg:ro"]
    async with codex.controller(work, binary, codex.MODEL, None, writable=True,
                                image=image(arm), extra_args=extra) as session:
        app, container, thread, env, _ = session
        with empty_database(container):
            print(slot, "starting", flush=True)
            result = await codex.run(app, thread, env, PROMPT, folder, CALIBRATION)
            dump(folder / "usage.json", result)
    for key, path in (("draft", work / ".draft"), ("final", work / source(arm))):
        if not path.exists():
            continue
        if (path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1
                or path.stat().st_size > 250_000):
            raise ValueError("Invalid submission")
        shutil.copyfile(path, folder / key)
    print(slot, result["stop"], result["budget"], flush=True)


async def dispatch(root, binary):
    """Use two isolated authors per wave and never repeat a dispatched slot."""
    pins = read_json(root / "manifest.json")
    if pins != manifest(root, binary, root / "tools") or (root / "prompt").read_text() != PROMPT:
        raise ValueError("Inputs changed after preflight")
    for block in schedule():
        for start in (0, 2):
            pending = [slot for slot in block[start:start+2] if not (root / slot).exists()]
            await asyncio.gather(*(turn(root, slot, binary, pins) for slot in pending))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--prepare", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.prepare:
        for arm in ARMS:
            stage(root / arm, args.prepare, arm)
        (root / "prompt").write_text(PROMPT)
        dump(root / "manifest.json", manifest(root, args.binary, root / "tools"))
    else:
        asyncio.run(dispatch(root, args.binary))
