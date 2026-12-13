"""CLI surface and the MCP stdio protocol, run as real subprocesses (no GPU needed)."""
import json
import subprocess
import sys
import os
import unittest
from pathlib import Path

os.environ["HERMES_VISION_FILE_LOG"] = "0"
ROOT = Path(__file__).resolve().parent.parent
ENTRY = str(ROOT / "hermes_vision.py")


def cli(*args, timeout=120):
    return subprocess.run([sys.executable, ENTRY, *args], capture_output=True, text=True, timeout=timeout,
                          encoding="utf-8", errors="replace")


class Cli(unittest.TestCase):
    def test_version_and_help(self):
        r = cli("--version")
        self.assertEqual(r.returncode, 0)
        self.assertIn("Hermes-Vision-Forge 0.", r.stdout)
        r = cli("--help")
        for cmd in ("install", "describe", "verify", "mcp", "register", "doctor", "restore", "uninstall", "set"):
            self.assertIn(cmd, r.stdout)

    def test_dry_run(self):
        r = cli("install", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("quant", r.stdout.lower())
        # 0.8.0: Hermes wiring and autostart are opt-in, and the plan says so
        self.assertIn("leave Hermes auxiliary.vision on your provider", r.stdout)
        self.assertIn("autostart off", r.stdout)
        # 0.8.1: the routing skill is opt-in (the bundle parks it); an
        # aggregator-covered client keeps its existing route
        self.assertIn("leave the routing skill uninstalled (opt-in: --skill)", r.stdout)
        self.assertIn("skipping any already reached through the uabs-toolbox aggregator", r.stdout)
        r = cli("install", "--dry-run", "--skill")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("install the hermes-vision routing skill (opt-in)", r.stdout)
        r = cli("install", "--dry-run", "--wire-hermes", "--autostart")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Hermes profile(s) (opt-in)", r.stdout)
        self.assertIn("autostart on", r.stdout)


    def test_describe_missing_file_fails_cleanly(self):
        env_note = "HERMES_VISION_NO_AUTOSTART"
        r = subprocess.run([sys.executable, ENTRY, "describe", str(ROOT / "nope-missing.png")], capture_output=True,
                           text=True, timeout=60, env={**__import__("os").environ, env_note: "1"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("image not found", r.stdout + r.stderr)


class Mcp(unittest.TestCase):
    def test_protocol(self):
        msgs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "vision_describe", "arguments": {"image": str(ROOT / "nope-missing.png")}}},
            {"jsonrpc": "2.0", "id": 5, "method": "ping"},
            {"jsonrpc": "2.0", "id": 6, "method": "bogus/method"},
        ]
        stdin = "".join(json.dumps(m) + "\n" for m in msgs) + "not json\n"
        r = subprocess.run([sys.executable, ENTRY, "mcp"], input=stdin, capture_output=True, text=True,
                           timeout=120, encoding="utf-8", env={**__import__("os").environ, "HERMES_VISION_NO_AUTOSTART": "1"})
        lines = [json.loads(l) for l in r.stdout.splitlines() if l.strip()]
        by_id = {m.get("id"): m for m in lines}
        self.assertEqual(by_id[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(by_id[1]["result"]["serverInfo"]["name"], "hermes-vision")
        names = [t["name"] for t in by_id[2]["result"]["tools"]]
        self.assertEqual(names, ["vision_identify", "vision_describe", "vision_tags", "vision_search",
                                 "vision_verify", "vision_batch", "vision_server"])
        for t in by_id[2]["result"]["tools"]:
            self.assertEqual(t["inputSchema"]["type"], "object")
        self.assertEqual(by_id[3]["error"]["code"], -32602)
        self.assertTrue(by_id[4]["result"]["isError"])
        self.assertIn("image not found", by_id[4]["result"]["content"][0]["text"])
        self.assertEqual(by_id[5]["result"], {})
        self.assertEqual(by_id[6]["error"]["code"], -32601)
        self.assertEqual(by_id[None]["error"]["code"], -32700)  # the "not json" line
        self.assertEqual(len(lines), 7)  # the notification got no reply
        for l in r.stdout.splitlines():  # stdout carries protocol only
            json.loads(l)


if __name__ == "__main__":
    unittest.main()
