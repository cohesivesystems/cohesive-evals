"""Validate offline controller binding and activity attribution without a model call."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "publication-inspection-384"))
from compare_activity import revised
from cohesive_evals.harness.codex import read_config
from runtime_tools import live_server


class RuntimeTests(unittest.TestCase):
    """Keep the database connection local and distinguish live calls from static snapshots."""

    def test_scoped_network(self):
        """Only the generated participant name may replace the controller placeholder."""
        base = {"args": ["run", "--network", "none", "image"]}
        server = live_server(base, "__participant__")
        self.assertEqual(base["args"][2], "none")
        with tempfile.TemporaryDirectory() as temp, patch("subprocess.check_output", return_value="[]"):
            manifest = Path(temp) / "mcp.json"
            manifest.write_text(json.dumps({"mcpServers": {"cohesive": server}}))
            with self.assertRaises(ValueError):
                read_config(manifest)
            with self.assertRaises(ValueError):
                read_config(manifest, "other")
            config = read_config(manifest, "order-author-example")
            self.assertIn("container:order-author-example", " ".join(config))
        with self.assertRaises(ValueError):
            live_server({"args": ["run", "--network", "host"]}, "other")

    def test_activities(self):
        """Count CLI and MCP publication actions consistently and separate mixed requests."""
        self.assertEqual("publication", revised(dict(type="mcpToolCall", tool="publication")))
        self.assertEqual("publication", revised(dict(type="commandExecution", command="cohesive publication")))
        self.assertEqual("mixed", revised(dict(type="commandExecution", command="cohesive database; cohesive publication")))
        self.assertEqual("inspection", revised(dict(type="mcpToolCall", tool="database")))
