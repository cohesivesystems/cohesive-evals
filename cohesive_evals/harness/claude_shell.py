"""Expose only a bounded shell inside one evaluator-created Docker workspace over stdio MCP."""
import re
import subprocess
import sys
import tempfile

from mcp.server.fastmcp import FastMCP

server = FastMCP("participant")


@server.tool()
def shell(command: str) -> str:
    """Run bash in /work in the offline participant container. Use heredocs to edit files. Each call starts fresh."""
    container = sys.argv[1]
    if not re.fullmatch(r"order-author-[0-9a-f]{12}", container):
        raise ValueError("Expected an evaluator container")
    shell_args = ["bash", "-s"]
    if sys.argv[2:] == ["--bounded"]:
        shell_args = ["/tools/bounded-output", "--participant-bash", "-s"]
    with tempfile.TemporaryFile() as log:
        result = subprocess.run(
            ["docker", "exec", "-i", container, "timeout", "-k", "3", "120", *shell_args],
            input=command.encode(), stdout=log, stderr=subprocess.STDOUT, timeout=135,
        )
        length = log.tell()
        log.seek(max(0, length - 24000))
        prefix = "Output truncated to last 24000 bytes.\n" if length > 24000 else ""
        return f"Exit {result.returncode}\n{prefix}" + log.read().decode(errors="replace")


if __name__ == "__main__":
    server.run()
