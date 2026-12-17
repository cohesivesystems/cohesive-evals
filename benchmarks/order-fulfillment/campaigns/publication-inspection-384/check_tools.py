"""Require matching package-bound signatures and compiled examples in the CLI and MCP."""
import asyncio
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "warehouse-capture-351"))
from parity import check


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    work = root / "trees/cohesive-mcp/work"
    examples = ("CaptureContext", "ElasticPublicationFixture", "ObservePublication")
    asyncio.run(asyncio.wait_for(check(root, work=work, examples=examples, database=True), timeout=120))
