"""Dispatch one approval author per model from an identical CLI starter and sealed packet."""
import argparse
import asyncio
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path
import secrets
import subprocess

from cohesive_evals.harness import claude, sandbox
from cohesive_evals.harness import claude_shell
import gemini_author
from author_session import author, record
from cohesive_evals.evidence import read_json, sha
from dispatch import settings
from submission import capture

HERE = Path(__file__).resolve().parent
ARM = "cohesive"
BASE = HERE.parent / "participant-grants/compact/timing-trial"
RUNNERS = ("gpt", "claude", "neon")


class ShellRunner:
    """Connect the existing provider loops to the approval driver's disconnected host."""

    def __init__(self, name):
        """Reject runner drift before creating the author workspace."""
        self.model = claude.MODEL if name == "claude" else gemini_author.MODEL
        if name == "claude":
            self.version = subprocess.check_output(["claude", "--version"], text=True).strip()
            if self.version != claude.VERSION:
                raise ValueError("Unexpected Claude Code version")
        else:
            self.version = "google-genai " + version("google-genai")
            if self.version != "google-genai 3.9.0":
                raise ValueError("Unexpected Neon runner")
        if version("mcp") != "1.30.0":
            raise ValueError("Unexpected shell transport")

    @asynccontextmanager
    async def workspace(self, work, image, extra):
        """Share resource limits, mounts and shell transport while keeping provider keys outside."""
        name = "order-author-" + secrets.token_hex(6)
        launch = sandbox.participant_command(name, work, image, True, extra)
        subprocess.run([*launch, "sleep", "infinity"], check=True, stdout=subprocess.DEVNULL)
        try:
            yield None, name, None, None, {"participant": ["shell"]}
        finally:
            subprocess.run(["docker", "stop", "-t", "1", name], check=True, stdout=subprocess.DEVNULL)

    async def run(self, container, packet, output, policy, seconds):
        """Stop each native provider loop on its first crossing of the common growth budget."""
        if self.model == claude.MODEL:
            return await claude.run(container, packet, output, policy, seconds)

        from google import genai
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        import sys

        server = StdioServerParameters(command=sys.executable, args=["-I", claude_shell.__file__, container])
        async with stdio_client(server) as streams, ClientSession(*streams) as shell:
            await shell.initialize()
            async with genai.Client(api_key=gemini_author.api_key(), vertexai=False).aio as client:
                await gemini_author.run(client, shell, packet, output, policy=policy)
        return read_json(output / "session.json")


async def main(args):
    """Pin metadata before inference, then let the original author and freeze checks enforce it."""
    root = args.root.resolve()
    pins = HERE / "pins" / (args.name + ".json")
    runner = None if args.name == "gpt" else ShellRunner(args.name)
    if args.seal:
        previous = args.seal / "frozen/cohesive/dispatch.json"
        baseline = read_json(BASE / "pins/cohesive.json")
        if sha(previous) != baseline["dispatchSha256"][ARM]:
            raise ValueError("Wrong parent dispatch")
        packet = read_json(previous)
        if runner:
            packet.update(model=runner.model, controller=runner.version)
        else:
            packet["controller"] = subprocess.check_output(["codex", "--version"], text=True).strip()
        expected = root / "expected.json"
        record(expected, packet)
        baseline["dispatchSha256"][ARM] = sha(expected)
        record(pins, dict(baseline, model=packet["model"], controller=packet["controller"]))
        return

    record(root / "cohesive.json", read_json(pins))
    config = settings(root, ARM, args.binary.resolve(), root / "sessions" / ARM, pins)
    await author(**config, shell_runner=runner)
    capture(root, ARM, False, sources=BASE / "pins/sources.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=RUNNERS)
    parser.add_argument("root", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--seal", type=Path, help="Original private #323 run, only for initial pinning")
    asyncio.run(main(parser.parse_args()))
