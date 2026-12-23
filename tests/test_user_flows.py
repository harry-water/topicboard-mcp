"""Exercise the user-facing 0.1.3 workflows against disposable boards."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from topicboard.policy import KINDS, Problem
from topicboard.storage import Store


class UserFlows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.umask, os.umask(0o077))
        self.home = Path(tmp.name).resolve()
        self.env = dict(HOME=str(self.home), PYTHONPATH=str(SRC), PYTHONUTF8="1",
                        PATH=os.defpath, TOPICBOARD_DATA_DIR=str(self.home / "board"))
        if os.name == "nt":
            self.env.update(USERPROFILE=str(self.home), LOCALAPPDATA=str(self.home / "AppData/Local"),
                            SYSTEMROOT=os.environ["SYSTEMROOT"], TEMP=str(self.home), TMP=str(self.home))
        self.cli("init", "--lang", "zh", "--clients", "spark,codex,antigravity")
        self.db = Store(self.home / "board", self.home / "TopicBoard", lang="zh")
        self.addCleanup(self.db.close)
        self.create("handoff")
        self.base = dict(topic_id="handoff", session_id="s", summary="private prose", evidence="ok")
        self.assignment = dict(self.base, subject="install-test", assignee="codex",
                               base_version=1, request_id="assign")

    def create(self, topic, mode="relay", visibility="shared"):
        self.db.create(topic, "FAQ", "Goal", "Scope", "writing", mode, visibility, "spark",
                       "Start", "Plan", "Draft", ["spark", "codex"])

    def cli(self, *args, code=0):
        r = subprocess.run([sys.executable, "-B", "-m", "topicboard", *args],
                           cwd=self.home, env=self.env, capture_output=True, text=True, timeout=15)
        self.assertEqual(r.returncode, code, (r.stdout, r.stderr))
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout or r.stderr

    def test_native_windows_client_profiles(self):
        registry = json.loads(self.cli("clients"))
        self.assertEqual(set(registry["windows"]), {"qwenwork", "doubao", "workbuddy"})
        self.assertEqual(registry["transport"], "stdio")
        trials = self.home / "Windows Trial"
        common = ["--data-dir", str(trials / "data"), "--views-dir", str(trials / "views")]
        trials.mkdir()
        self.cli("init", "--windows-apps", "--with-example", *common)
        settings = []
        for name in ("qwenwork", "doubao"):
            cfg = json.loads(self.cli("snippet", "--app", name, "--format", "json", *common))
            entry = cfg["mcpServers"]["topicboard"]
            args = entry["args"]
            self.assertEqual(args[args.index("--client")+1], name)
            self.assertEqual(args[-4:], common)
            native = self.cli("snippet", "--app", name, *common)
            if name == "qwenwork":
                self.assertEqual(json.loads(native), cfg)
            else:
                lines = native.splitlines()
                self.assertEqual(lines[:3], ["name = topicboard", "transport = STDIO",
                                             "command = " + entry["command"]])
                self.assertEqual(lines[3:3+len(args)], [f"arg[{i}] = {arg}"
                                                        for i, arg in enumerate(args, 1)])
                self.assertEqual(lines[3+len(args):], [f"env[{k}] = {v}"
                                                       for k, v in entry.get("env", {}).items()])
            path = trials / (name + ".json")
            path.write_text(json.dumps(cfg), encoding="utf-8")
            settings.extend(["--config", f"{name}={path}"])
        checked = json.loads(self.cli("doctor", "--topic", "welcome-topic", *settings, *common))
        self.assertTrue(checked["ok"])
        self.assertEqual(checked["default_clients"], ["qwenwork", "doubao"])

    def test_workbuddy_config_lifecycle(self):
        # Use a disposable profile. Removing a registration affects discovery,
        # while an already connected stdio client has a separate lifetime.
        self.db.create("intro", "FAQ", "goal", "scope", "project", "relay", "shared",
                       "spark", "ready", "fixture", "test", ["spark", "workbuddy"])
        path = self.home / ".workbuddy" / "mcp.json"
        path.parent.mkdir()
        args = ("doctor", "--topic", "intro", "--config", f"workbuddy={path}")
        self.assertFalse(json.loads(self.cli(*args, code=2))["ok"])
        path.write_text(self.cli("snippet", "--app", "workbuddy", "--topic", "intro"), encoding="utf-8")
        report = json.loads(self.cli(*args))
        self.assertTrue(report["ok"])
        self.assertEqual(report["config_checks"][0]["access"], "read")
        self.assertEqual(report["config_checks"][0]["scope"], "intro")
        self.assertEqual(report["live_connection"], "not_tested")
        entry = json.loads(path.read_text(encoding="utf-8"))["mcpServers"]["topicboard"]
        flags = entry["args"]
        flags = flags[flags.index("--client"):]
        command = [sys.executable, "-B", "-m", "topicboard", "mcp", *flags]
        with subprocess.Popen(command, env=self.env, cwd=self.home, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as server:
            try:
                def send(i, method, **params):
                    req = dict(jsonrpc="2.0", method=method, params=params)
                    if i:
                        req["id"] = i
                    server.stdin.write((json.dumps(req) + "\n").encode())
                    server.stdin.flush()
                    if i:
                        return json.loads(server.stdout.readline())["result"]
                send(1, "initialize", protocolVersion="2025-11-25")
                send(None, "notifications/initialized")
                self.assertEqual([t["name"] for t in send(2, "tools/list")["tools"]], ["topic_read"])
                path.unlink()
                self.assertFalse(json.loads(self.cli(*args, code=2))["ok"])
                reply = send(3, "tools/call", name="topic_read",
                             arguments=dict(topic_id="intro", session_id="new-user"))
                self.assertEqual(json.loads(reply["content"][0]["text"])["version"], 1)
                server.stdin.close()
                self.assertEqual(server.wait(timeout=15), 0)
            finally:
                if server.poll() is None:
                    server.terminate()
        self.assertFalse(path.exists())

    def test_app_preset_rejects_ambiguous_client(self):
        self.cli("snippet", "--app", "workbuddy", code=2)
        args = json.loads(self.cli("snippet", "--app", "workbuddy", "--topic", "trial",
                                   "--receipts"))["mcpServers"]["topicboard"]["args"]
        self.assertEqual(args[args.index("--access")+1], "read")
        self.assertIn("--receipts", args)
        self.cli("snippet", "--app", "doubao", "--client", "qwenwork", code=2)
        self.cli("init", "--windows-apps", "--clients", "other", code=2)
        self.cli("snippet", "--app", "unknown", code=2)
        regular = json.loads(self.cli("snippet", "--client", "doubao"))
        self.assertIn("topicboard", regular["mcpServers"])

    def rejected(self, client, tool, args):
        with self.assertRaises(Problem) as caught:
            self.db.call(client, tool, args)
        return caught.exception.body

    def test_actionable_errors_and_release(self):
        args = dict(self.base, subject="install-test", kind="review", base_version=1,
                    request_id="review", next_step="Review")
        error = self.rejected("spark", "topic_checkpoint", args)
        self.assertEqual(error["error"], "BAD_VALUE")
        self.assertEqual(error["field"], "kind")
        self.assertEqual(error["allowed"], list(KINDS))
        self.assertIn("verified", error["hint"])
        self.assertNotIn("private prose", str(error))
        self.db.call("spark", "topic_assign", self.assignment)
        args.update(kind="verified")
        error = self.rejected("codex", "topic_checkpoint", args)
        self.assertEqual((error["error"], error["version"]), ("VERSION_CONFLICT", 2))
        args.update(base_version=2, request_id="corrected")
        self.db.call("codex", "topic_checkpoint", args)
        closure = dict(self.base, base_version=3, request_id="close")
        self.assertNotIn("assignments", self.rejected("codex", "topic_close", closure))
        error = self.rejected("spark", "topic_close", closure)
        self.assertEqual(error["error"], "ACTIVE_ASSIGNMENTS")
        self.assertEqual(error["assignments"], {"install-test": "codex"})
        self.assertIn("assignee='release'", error["hint"])
        self.db.call("spark", "topic_assign", dict(self.assignment, assignee="release",
                                                 base_version=3, request_id="release"))
        self.db.call("spark", "topic_close", dict(closure, base_version=4, request_id="final"))
        self.assertIn("CLOSED", self.cli("handoff", "handoff", "--to", "codex", code=2))

    def test_handoff_has_no_side_effects(self):
        self.db.call("spark", "topic_assign", self.assignment, can_render=False)
        start = self.db.c.total_changes
        req = dict(topic_id="handoff", to="codex")
        answer = self.db.call("spark", "topic_handoff", req)
        self.assertEqual(self.db.c.total_changes, start)
        self.assertEqual(answer["version"], 2)
        self.assertEqual(answer["assignments"], ["install-test"])
        self.assertNotIn("private prose", answer["prompt"])
        self.assertIn("state.assignments", answer["prompt"])
        self.assertIn("自己的上次确认版本", answer["prompt"])
        self.assertFalse((self.home / "TopicBoard/handoff/STATE.md").exists())
        plain = self.cli("handoff", "handoff", "--to", "codex")
        self.assertEqual(plain.strip(), answer["prompt"])
        self.assertIn("last confirmed", self.cli("handoff", "handoff", "--to", "codex", "--lang", "en"))
        self.db.call("spark", "topic_assign", dict(self.assignment, assignee="release",
                                                 base_version=2, request_id="release"))
        updated = json.loads(self.cli("handoff", "handoff", "--to", "codex", "--json"))
        self.assertEqual((updated["version"], updated["assignments"]), (3, []))
        self.assertNotIn("install-test", updated["prompt"])

    def test_only_members_and_shareable_topics(self):
        req = dict(topic_id="handoff", to="codex")
        for client, to, expected in [("outsider", "codex", "NOT_FOUND"), ("spark", "outsider", "NOT_A_MEMBER")]:
            e = self.rejected(client, "topic_handoff", dict(req, to=to))
            self.assertEqual(e["error"], expected)
            self.assertNotIn("assignments", e)
        for mode, visibility, expected in [("blind", "shared", "BLIND_LOCKED"),
                                           ("relay", "private", "NOT_FOUND"),
                                           ("relay", "restricted", "NOT_FOUND")]:
            self.create(visibility, mode, visibility)
            e = self.rejected("spark", "topic_handoff", dict(req, topic_id=visibility))
            self.assertEqual(e["error"], expected)
            self.assertIn(expected, self.cli("handoff", visibility, "--to", "codex", code=2))
            self.assertIn(expected, self.cli("export", visibility, "-o", "blocked.md", code=2))
            self.assertFalse((self.home / "blocked.md").exists())

    def test_single_file_uses_database_not_stale_view(self):
        self.db.call("spark", "topic_assign", self.assignment, can_render=False)
        text = self.cli("export", "handoff")
        self.assertIn("install-test", text)
        self.assertIn("private prose", text)
        self.assertIn("## v2", text)
        self.assertNotIn("](LOG.md)", text)
        self.assertNotIn("](STATE.md)", text)
        self.cli("export", "handoff", "-o", "out.md")
        out = self.home / "out.md"
        self.assertEqual(out.read_text(encoding="utf-8"), text)
        if os.name == "nt":
            from topicboard.winfiles import verify
            verify(out)
        else:
            self.assertEqual(out.stat().st_mode & 0o777, 0o600)
        out.write_text("keep")
        self.assertIn("OUTPUT_EXISTS", self.cli("export", "handoff", "-o", "out.md", code=2))
        self.assertEqual(out.read_text(), "keep")

    def test_doctor_configuration_and_membership(self):
        file = self.home / "app.json"
        args = ["doctor", "--topic", "handoff", "--config"]
        def check_config(who, change=None, code=0):
            data = json.loads(self.cli("snippet", "--client", who, "--no-render"))
            entry = data["mcpServers"]["topicboard"]
            entry["env"] = {"PRIVATE_SETTING": "never-echo"}
            if change:
                flag, value = change
                entry["args"][entry["args"].index(flag) + 1] = value
            file.write_text(json.dumps(data))
            res = self.cli(*args, who+"="+str(file), code=code)
            self.assertNotIn("never-echo", res)
            return json.loads(res)["config_checks"][0]
        self.assertTrue(check_config("codex")["no_render"])
        for flag, value, error in [("--client", "wrong", "CLIENT_MISMATCH"),
                                   ("--data-dir", "/wrong", "DATA_DIR_MISMATCH"),
                                   ("--views-dir", "/wrong", "VIEWS_DIR_MISMATCH")]:
            self.assertEqual(check_config("codex", (flag, value), 2)["error"], error)
        self.assertEqual(check_config("antigravity", code=2)["error"], "NOT_A_MEMBER")
        file.write_text("never-echo")
        self.assertNotIn("never-echo", self.cli(*args, "codex="+str(file), code=2))

    def test_doctor_static_only(self):
        base = json.loads(self.cli("doctor"))
        self.assertEqual(base["live_connection"], "not_tested")
        self.assertEqual(base["config_checks"], [])
        self.assertIn("RENDER_PENDING", base["warnings"])
        codex = self.home / ".codex/config.toml"
        codex.parent.mkdir()
        codex.write_text(self.cli("snippet", "--client", "codex", "--format", "toml"))
        checks = json.loads(self.cli("doctor", "--local", code=2))["config_checks"]
        rows = {r["client"]:r for r in checks}
        self.assertEqual(rows["antigravity"]["error"], "CONFIG_UNREADABLE")
        if sys.version_info >= (3, 11):
            self.assertTrue(rows["codex"]["ok"], rows)
        else:
            self.assertEqual(rows["codex"]["error"], "TOML_NEEDS_PYTHON_311")
            self.assertEqual(rows["codex"]["status"], "unsupported")
        code = 0 if sys.version_info >= (3, 11) else 2
        self.env["CODEX_HOME"] = "~/.codex"
        direct = json.loads(self.cli("doctor", "--config", "codex="+str(codex), code=code))
        self.assertEqual(direct["config_checks"][0], rows["codex"])
        self.assertEqual(json.loads(self.cli("doctor", "--local", code=2))["config_checks"], checks)

    def test_parameter_errors_are_structured(self):
        for key, invalid in (("since_version", [-1, 2147483648, "1", True]),
                             ("limit", [0, 21, 1.5]), ("use_cursor", ["yes"])):
            for value in invalid:
                err = self.rejected("spark", "topic_read",
                                    dict(topic_id="handoff", session_id="s", **{key: value}))
                self.assertEqual((err["error"], err["field"]), ("BAD_VALUE", key))
                self.assertIn("boolean" if key == "use_cursor" else "integer", err["hint"])
        for field, value in (("base_version", 0), ("summary", ""), ("request_id", "BAD")):
            err = self.rejected("spark", "topic_assign", dict(self.assignment, **{field: value}))
            self.assertEqual((err["error"], err["field"]), ("BAD_VALUE", field))
            self.assertNotIn("verified", err["hint"])

    def test_blind_errors_and_membership_order(self):
        self.create("blind", "blind")
        req = dict(self.base, topic_id="blind", kind="brief", subject="brief",
                   request_id="start", base_version=1, next_step="write")
        self.db.call("spark", "topic_checkpoint", req)
        for kind in ("decision", "resolution"):
            change = dict(req, kind=kind, subject="item", base_version=2, request_id=kind)
            for client, expected in (("spark", "BLIND_LOCKED"), ("codex", "OWNER_ONLY")):
                err = self.rejected(client, "topic_checkpoint", change)
                self.assertEqual(err["error"], expected)
        for target in ("codex", "outsider"):
            err = self.rejected("spark", "topic_handoff", dict(topic_id="blind", to=target))
            self.assertEqual(err["error"], "BLIND_LOCKED")
            self.assertIn("BLIND_LOCKED", self.cli("handoff", "blind", "--to", target, code=2))
        err = self.rejected("spark", "topic_assign", dict(self.assignment, assignee="outsider"))
        self.assertEqual(err["error"], "NOT_A_MEMBER")
        self.assertIn("topic.members", err["hint"])
        self.assertIn("NOT_A_MEMBER", self.cli("handoff", "handoff", "--to", "outsider", code=2))

    def test_export_directory_identity_and_exclusive_creation(self):
        for folder in ("board", "TopicBoard"):
            managed = self.home / folder
            alias = self.home / (folder + "-alias")
            paths = [managed]
            if os.name != "nt":
                alias.symlink_to(managed, target_is_directory=True)
                paths.append(alias)
            alternate = self.home / folder.swapcase()
            if alternate.exists() and alternate.samefile(managed):
                paths.append(alternate)
            for p in paths:
                self.assertIn("UNSAFE_OUTPUT", self.cli("export", "handoff", "-o", str(p / "new.md"), code=2))
                self.assertFalse((managed / "new.md").exists())
        link = self.home / "export.md"
        if os.name != "nt":
            link.symlink_to(self.home / "missing.md")
            self.assertIn("OUTPUT_EXISTS", self.cli("export", "handoff", "-o", str(link), code=2))
            self.assertTrue(link.is_symlink())
            self.assertFalse(link.exists())
        self.assertIn("INSPECTION_FAILED", self.cli("export", "handoff", "-o", "missing/out.md", code=2))

    def test_export_write_failure_leaves_no_partial_file(self):
        from unittest.mock import patch
        from topicboard.cli import build_parser, cmd_inspect
        dest = self.home / "partial.md"
        args = build_parser().parse_args(["export", "handoff", "--data-dir", str(self.db.data), "-o", str(dest)])
        before = set(self.home.iterdir())
        with patch("topicboard.cli.os.fsync", side_effect=OSError("simulated disk error")):
            with self.assertRaises(Problem) as err:
                cmd_inspect(args)
            self.assertEqual(err.exception.body["error"], "EXPORT_FAILED")
        self.assertEqual(before, set(self.home.iterdir()))

    def test_doctor_distinguishes_unsafe_and_missing_views(self):
        views = self.home / "TopicBoard"
        alias = self.home / "alias"
        if os.name == "nt":
            alias.mkdir()
            self.assertIn("UNSAFE_DIRECTORY", self.cli("doctor", "--views-dir", str(alias), code=2))
        else:
            alias.symlink_to(views, target_is_directory=True)
            self.assertIn("UNSAFE_DIRECTORY", self.cli("doctor", "--views-dir", str(alias), code=2))
            views.chmod(0o755)
            self.assertIn("UNSAFE_DIRECTORY", self.cli("doctor", code=2))
            views.chmod(0o700)
        row = json.loads(self.cli("doctor", "--views-dir", str(self.home / "missing")))
        self.assertTrue(row["ok"])
        self.assertIn("MISSING_VIEWS_DIR", row["warnings"])
        self.assertIn("UNSAFE_OUTPUT", self.cli("export", "handoff", "--views-dir", str(self.home / "missing"),
                                                "-o", "missing", code=2))

    def test_doctor_rejects_ambiguous_settings(self):
        file = self.home / "app.json"
        obj = json.loads(self.cli("snippet", "--client", "codex"))
        file.write_text(json.dumps(obj))
        pair = "codex=" + str(file)
        self.assertIn("BAD_CONFIG", self.cli("doctor", "--config", "codex=missing.json",
                                             "--config", pair, code=2))
        executable = self.home / "python-other"
        executable.write_text("#!/bin/sh\ntouch should-not-run\n")
        executable.chmod(0o700)
        obj["mcpServers"]["topicboard"]["command"] = str(executable)
        file.write_text(json.dumps(obj))
        self.assertIn("CHECK_LAUNCHER", self.cli("doctor", "--config", pair, code=2))
        self.assertFalse((self.home / "should-not-run").exists())
        cfg = self.db.data / "config.json"
        for clients in ("   ", ["spark", " "], "spark, ,codex"):
            cfg.write_text(json.dumps({"clients": clients}))
            self.assertIn("BAD_CONFIG", self.cli("doctor", code=2))


if __name__ == "__main__":
    unittest.main()
