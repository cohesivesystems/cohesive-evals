"""Commands supplied by trusted fixture configuration for isolated builds."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Runtime:
    """Trusted commands for compiling, migrating and serving a frozen workspace."""

    build: tuple[str, ...]
    program: tuple[str, ...]
    listen: tuple[str, ...] = ()
    prepare: tuple[str, ...] = ()


def dotnet(project, dll, url):
    """Return locked .NET build and ASP.NET launch commands for a project."""
    return Runtime(
        ("dotnet", "build", project, "-m:1", "-p:RestoreLockedMode=true"),
        ("dotnet", dll),
        ("--urls", url),
    )


def node(entrypoint, modules):
    """Use the image's offline dependency tree to compile and run TypeScript."""
    return Runtime(
        ("node_modules/.bin/tsc",),
        ("node", entrypoint),
        prepare=("ln", "-s", modules, "node_modules"),
    )
