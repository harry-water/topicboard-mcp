"""Regression tests for relay state, discovery, CLI receipts and board selection."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))
from topicboard.policy import Problem
from topicboard.storage import Store, claim_key


class HandoffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.umask, os.umask(0o077))
        self.home = Path(tmp.name).resolve()
        self.env = dict(HOME=str(self.home), PYTHONPATH=str(SRC), PYTHONUTF8="1",
                        PATH=os.environ.get("PATH", os.defpath))
        if os.name == "nt":
            self.env["USERPROFILE"] = str(self.home)
            for key in ("SYSTEMROOT", "PATHEXT"):
                if key in os.environ:
                    self.env[key] = os.environ[key]
        self.db = Store(self.home / "data", self.home / "views", initialize=True)
        self.addCleanup(self.db.close)
        self.db.create("t", "Example", "Goal", "Scope", "project", "relay", "shared",
                       "a", "Start", "Plan", "Check", ["a", "b", "c"])
        self.version = 1

    def write(self, client, summary, kind="verified", **kw):
        tool = {"closed": "close", "assignment": "assign"}.get(kind, "checkpoint")
        args = dict(topic_id="t", session_id=client + "-1", base_version=self.version,
                    request_id="r" + str(self.version), summary=summary, evidence="test")
        if tool == "checkpoint":
            args.update(subject="metric", kind=kind, next_step="Review")
        reply = self.db.call(client, "topic_" + tool, dict(args, **kw), can_render=False)
        self.version = reply["version"]
        return reply

    def state(self):
        return self.db.call("a", "topic_read", dict(topic_id="t", session_id="check"))["state"]

    def blocked(self):
        with self.assertRaises(Problem) as exc:
            self.write("a", "Done", "closed")
        self.assertEqual(exc.exception.body["error"], "OPEN_ISSUES")

    def test_two_agree_then_second_changes(self):
        self.write("a", "pass")
        self.assertFalse(self.write("b", "pass")["conflict"])
        self.assertTrue(self.write("b", "fail")["conflict"])
        self.assertEqual([v["client"] for v in self.state()["conflicts"]["metric"]], ["a", "b"])
        self.blocked()
        self.write("a", "pass", "resolution")
        self.assertTrue(self.write("a", "Done", "closed")["ok"])

    def test_first_changes_and_reverting_does_not_clear(self):
        self.write("a", "pass")
        self.write("b", "pass")
        self.assertTrue(self.write("a", "fail")["conflict"])
        self.assertTrue(self.write("a", "pass")["conflict"])
        self.blocked()

    def test_duration_equivalence_is_narrow(self):
        self.write("a", "p99 is 18ms")
        self.assertFalse(self.write("b", "p99 = 18 ms")["conflict"])
        self.assertFalse(self.write("c", "p99: 18 毫秒")["conflict"])
        for text in ("p95 = 18 ms", "p99 = 18 s", "p99 is -18ms", "p99 is 18ms on staging"):
            self.assertNotEqual(claim_key("p99 is 18ms"), claim_key(text))
        self.assertEqual(claim_key("18ms"), claim_key("18 毫秒"))

    def test_evidence_after_resolution(self):
        self.write("a", "p99 = 18 ms")
        self.write("b", "p99 = 19 ms")
        self.write("a", "p99 = 18 ms", "resolution")
        self.assertFalse(self.write("b", "p99 is 18ms")["conflict"])
        self.assertTrue(self.write("b", "p99 = 99 ms")["conflict"])
        self.blocked()
        self.write("a", "p99 = 99 ms", "resolution")
        self.assertTrue(self.write("b", "p99 = 18 ms")["conflict"])
        self.blocked()

    def test_all_active_assignments_survive_compaction(self):
        for n in range(8):
            self.write("a", "Review", "assignment", subject="task-" + str(n), assignee="b")
        self.write("a", "Done", "assignment", subject="task-2", assignee="release")
        state = self.state()
        self.assertEqual(len(state["assignments"]), 7)
        self.assertIn("task-0", state["assignments"])
        self.assertNotIn("task-2", state["assignments"])
        self.assertIn("task-0", (self.home / "views/t/STATE.md").read_text(encoding="utf-8"))

    def cli(self, *args, extra=None):
        out = subprocess.run([sys.executable, "-B", "-m", "topicboard", *args],
                             env={**self.env, **(extra or {})}, cwd=self.home, capture_output=True,
                             text=True, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_snippet_uses_effective_directories_in_clean_environment(self):
        self.cli("init", "--with-example")
        custom = {"TOPICBOARD_DATA_DIR": str(self.home / "other data"),
                  "TOPICBOARD_VIEWS_DIR": str(self.home / "other views")}
        self.cli("init", extra=custom)
        snippet = self.cli("snippet", "--client", "codex", extra=custom)["mcpServers"]["topicboard"]
        for flag, key in [("--data-dir", "TOPICBOARD_DATA_DIR"), ("--views-dir", "TOPICBOARD_VIEWS_DIR")]:
            self.assertEqual(snippet["args"][snippet["args"].index(flag) + 1], custom[key])
        messages = [
            dict(id=1, method="initialize", params={"protocolVersion": "2025-11-25"}),
            dict(method="notifications/initialized"),
            dict(id=2, method="tools/call", params={"name": "topic_list", "arguments": {}}),
        ]
        result = subprocess.run([snippet["command"], *snippet["args"]],
                                env={**self.env, **snippet.get("env", {})}, cwd=self.home,
                                input="".join(json.dumps(dict(jsonrpc="2.0", **m)) + "\n" for m in messages),
                                text=True, capture_output=True, check=True, timeout=15)
        body = json.loads(result.stdout.splitlines()[-1])["result"]["content"][0]["text"]
        self.assertEqual(json.loads(body)["topics"], [])

    def test_uvx_snippet_uses_launcher(self):
        folder = self.home / "bin"
        folder.mkdir()
        launcher = folder / ("uvx.exe" if os.name == "nt" else "uvx")
        launcher.touch(mode=0o700)
        snippet = self.cli("snippet", "--uvx", "--client", "b", extra={"PATH": str(folder)})
        entry = snippet["mcpServers"]["topicboard"]
        self.assertEqual(os.path.normcase(entry["command"]), os.path.normcase(str(launcher)))
        self.assertEqual(entry["args"][:3], ["topicboard-mcp", "--client", "b"])

    def test_reveal_and_create_are_committed_when_views_are_unavailable(self):
        self.cli("init", "--clients", "a,b")
        blocked = self.home / "unavailable"
        if os.name == "nt":
            blocked.write_text("not a directory", encoding="utf-8")
        else:
            blocked.mkdir()
            blocked.chmod(0o755)
        flags = ["--views-dir", str(blocked)]
        created = self.cli("create", "test", "--title", "T", "--goal", "G", "--scope", "S",
                           "--mode", "blind", *flags)
        result = self.cli("reveal", "test", "--approval-ref", "sample", "--confirm-current", *flags)
        for reply in (created, result):
            self.assertTrue(reply["ok"] and reply["committed"])
            self.assertEqual(reply["projection"], "pending")
            self.assertIn("render", reply["hint"])
        self.assertTrue(result["revealed"] and Path(result["backup"]).is_file())
        self.assertEqual(self.cli("show", "test")["topic"]["revealed"], 1)
        self.assertTrue(self.cli("render")["ok"])

    def test_index_reserved(self):
        with self.assertRaises(Problem) as exc:
            self.db.create("index.md", "Title", "Goal", "Scope", "project", "relay", "shared",
                           "a", "Start", "Plan", "Check", ["a"])
        self.assertEqual(exc.exception.body["error"], "RESERVED_TOPIC_ID")
        self.assertEqual(self.db.flush(force=True), "ready")

    def test_three_process_relay_and_concurrent_writes(self):
        run = subprocess.run([sys.executable, "-B", str(ROOT / "examples/relay.py")],
                             capture_output=True, text=True, env=self.env, timeout=45)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("v7 ", run.stdout)
