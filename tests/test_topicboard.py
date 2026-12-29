"""Zero-dependency test suite for TopicBoard."""
from __future__ import annotations

import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from topicboard.config import default_views_dir, load_settings, write_config
from topicboard.policy import Problem
from topicboard.server import dump_json, serve
from topicboard.storage import Store, verify_integrity


class TopicBoardTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._old_umask = os.umask(0o077)
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.data = self.base / "data"
        self.views = self.base / "views"
        self.store = Store(self.data, self.views, initialize=True, lang="en", tz="utc")

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()
        os.umask(self._old_umask)

    def _create_parallel(self, topic_id: str = "api-refactor", members=("claude", "codex")) -> None:
        self.store.create(
            topic_id=topic_id,
            title="API Refactor",
            goal="Migrate auth middleware cleanly.",
            scope="Only auth module; no billing edits.",
            template="technical",
            mode="parallel",
            visibility="shared",
            owner=members[0],
            summary="Opened parallel topic.",
            evidence="init-ref-1",
            next_step="Read state and plan subtasks.",
            members=members,
        )

    def _create_blind(self, topic_id: str = "arch-bakeoff", members=("claude", "codex", "cursor")) -> None:
        self.store.create(
            topic_id=topic_id,
            title="Architecture Bake-off",
            goal="Independently evaluate storage engines before comparing.",
            scope="No cross-reading prior to admin reveal.",
            template="research",
            mode="blind",
            visibility="shared",
            owner=members[0],
            summary="Opened blind evaluation topic.",
            evidence="bakeoff-1",
            next_step="Owner posts shared brief.",
            members=members,
        )

    def test_subset_members_render_and_symlink_parent_works(self) -> None:
        # On macOS tempfile lives under /var -> /private/var; Store resolves roots safely.
        # Creating a topic with only 2 members must still render Markdown views cleanly.
        self._create_parallel("subset-topic", members=("claude", "codex"))
        self.assertEqual(self.store.flush(), "ready")
        index_md = (self.views / "INDEX.md").read_text(encoding="utf-8")
        state_md = (self.views / "subset-topic" / "STATE.md").read_text(encoding="utf-8")
        self.assertIn("subset-topic/STATE.md", index_md)
        self.assertIn("API Refactor", state_md)
        self.assertIn("`claude`, `codex`", state_md)
        # Non-member cannot see the topic
        res = self.store.call("cursor", "topic_list", {})
        self.assertEqual(res["topics"], [])
        with self.assertRaises(Problem) as ctx:
            self.store.call("cursor", "topic_read", {"topic_id": "subset-topic", "session_id": "s1"})
        self.assertEqual(ctx.exception.body["error"], "NOT_FOUND")

    def test_cas_idempotency_and_delta_cursor_paging(self) -> None:
        self._create_parallel()
        r1 = self.store.call("claude", "topic_read", {"topic_id": "api-refactor", "session_id": "c1"})
        self.assertEqual(r1["version"], 1)
        self.assertIn("state", r1)

        # Write v2
        req = {
            "topic_id": "api-refactor",
            "session_id": "c1",
            "base_version": 1,
            "request_id": "req-001",
            "subject": "tests",
            "kind": "progress",
            "summary": "Added baseline auth test suite.",
            "evidence": "pytest 12 passed",
            "next_step": "Refactor token parser.",
        }
        w1 = self.store.call("claude", "topic_checkpoint", req)
        self.assertTrue(w1["ok"])
        self.assertFalse(w1["replayed"])
        self.assertEqual(w1["version"], 2)

        # Exact replay returns replayed=True without creating duplicate events
        w1_dup = self.store.call("claude", "topic_checkpoint", req)
        self.assertTrue(w1_dup["replayed"])
        self.assertEqual(w1_dup["version"], 2)

        # Reusing request_id with altered payload fails with REQUEST_REUSED
        altered = {**req, "summary": "Different text"}
        with self.assertRaises(Problem) as ctx:
            self.store.call("claude", "topic_checkpoint", altered)
        self.assertEqual(ctx.exception.body["error"], "REQUEST_REUSED")

        # Stale base_version fails with VERSION_CONFLICT
        stale = {
            **req,
            "session_id": "x1",
            "request_id": "req-stale",
            "base_version": 1,
        }
        with self.assertRaises(Problem) as ctx:
            self.store.call("codex", "topic_checkpoint", stale)
        self.assertEqual(ctx.exception.body["error"], "VERSION_CONFLICT")
        self.assertEqual(ctx.exception.body["version"], 2)

        # Add v3 so codex can page 1 event at a time from version 0
        self.store.call(
            "codex",
            "topic_checkpoint",
            {
                "topic_id": "api-refactor",
                "session_id": "x1",
                "base_version": 2,
                "request_id": "req-002",
                "subject": "parser",
                "kind": "verified",
                "summary": "JWT parser handles clock skew.",
                "evidence": "unit test #44",
                "next_step": "Review PR.",
            },
        )
        p1 = self.store.call(
            "codex",
            "topic_read",
            {"topic_id": "api-refactor", "session_id": "pager", "since_version": 0, "limit": 2},
        )
        self.assertNotIn("state", p1)
        self.assertEqual([e["version"] for e in p1["events"]], [1, 2])
        self.assertTrue(p1["has_more"])
        self.assertEqual(p1["next_since_version"], 2)

        p2 = self.store.call(
            "codex",
            "topic_read",
            {"topic_id": "api-refactor", "session_id": "pager", "use_cursor": True, "limit": 2},
        )
        self.assertEqual([e["version"] for e in p2["events"]], [3])
        self.assertFalse(p2["has_more"])
        self.assertEqual(p2["next_since_version"], 3)

    def test_conflict_detection_resolution_assignments_and_close_guards(self) -> None:
        self._create_parallel()
        # Same client updating its own verified claim must NOT self-conflict
        self.store.call(
            "claude",
            "topic_checkpoint",
            {
                "topic_id": "api-refactor",
                "session_id": "c1",
                "base_version": 1,
                "request_id": "v-0",
                "subject": "latency",
                "kind": "verified",
                "summary": "p99 latency is 25ms.",
                "evidence": "bench run 0",
                "next_step": "Re-test after warm-up.",
            },
        )
        w_same = self.store.call(
            "claude",
            "topic_checkpoint",
            {
                "topic_id": "api-refactor",
                "session_id": "c1",
                "base_version": 2,
                "request_id": "v-1",
                "subject": "latency",
                "kind": "verified",
                "summary": "p99 latency is 18ms.",
                "evidence": "bench run A",
                "next_step": "Confirm on staging.",
            },
        )
        self.assertFalse(w_same["conflict"])

        # A second client disagreeing on the same subject auto-triggers conflict
        w_conflict = self.store.call(
            "codex",
            "topic_checkpoint",
            {
                "topic_id": "api-refactor",
                "session_id": "x1",
                "base_version": 3,
                "request_id": "v-2",
                "subject": "latency",
                "kind": "verified",
                "summary": "p99 latency is 42ms.",
                "evidence": "bench run B",
                "next_step": "Reconcile benchmark flags.",
            },
        )
        self.assertTrue(w_conflict["conflict"])

        # Non-owner cannot resolve conflict
        with self.assertRaises(Problem) as ctx:
            self.store.call(
                "codex",
                "topic_checkpoint",
                {
                    "topic_id": "api-refactor",
                    "session_id": "x1",
                    "base_version": 4,
                    "request_id": "res-bad",
                    "subject": "latency",
                    "kind": "resolution",
                    "summary": "Use run B.",
                    "evidence": "staging",
                    "next_step": "Done",
                },
            )
        self.assertEqual(ctx.exception.body["error"], "OWNER_ONLY")

        # Owner cannot close while conflict is open
        with self.assertRaises(Problem) as ctx:
            self.store.call(
                "claude",
                "topic_close",
                {
                    "topic_id": "api-refactor",
                    "session_id": "c1",
                    "base_version": 4,
                    "request_id": "close-1",
                    "summary": "Done.",
                    "evidence": "all green",
                },
            )
        self.assertEqual(ctx.exception.body["error"], "OPEN_ISSUES")

        # Owner assigns task, then resolves conflict
        self.store.call(
            "claude",
            "topic_assign",
            {
                "topic_id": "api-refactor",
                "session_id": "c1",
                "base_version": 4,
                "request_id": "assign-1",
                "subject": "bench-recheck",
                "assignee": "codex",
                "summary": "Codex owns benchmark alignment.",
                "evidence": "owner assignment",
            },
        )
        self.store.call(
            "claude",
            "topic_checkpoint",
            {
                "topic_id": "api-refactor",
                "session_id": "c1",
                "base_version": 5,
                "request_id": "res-1",
                "subject": "latency",
                "kind": "resolution",
                "summary": "Aligned flags: verified p99 is 22ms.",
                "evidence": "bench run C",
                "next_step": "Release assignment and close.",
            },
        )

        # Cannot close while assignment is active
        with self.assertRaises(Problem) as ctx:
            self.store.call(
                "claude",
                "topic_close",
                {
                    "topic_id": "api-refactor",
                    "session_id": "c1",
                    "base_version": 6,
                    "request_id": "close-2",
                    "summary": "Done.",
                    "evidence": "all green",
                },
            )
        self.assertEqual(ctx.exception.body["error"], "ACTIVE_ASSIGNMENTS")

        # Release assignment and close cleanly
        self.store.call(
            "claude",
            "topic_assign",
            {
                "topic_id": "api-refactor",
                "session_id": "c1",
                "base_version": 6,
                "request_id": "assign-rel",
                "subject": "bench-recheck",
                "assignee": "release",
                "summary": "Benchmark check complete.",
                "evidence": "bench run C",
            },
        )
        closed = self.store.call(
            "claude",
            "topic_close",
            {
                "topic_id": "api-refactor",
                "session_id": "c1",
                "base_version": 7,
                "request_id": "close-3",
                "summary": "Auth refactor verified and closed.",
                "evidence": "PR #101 green",
            },
        )
        self.assertTrue(closed["ok"])
        self.assertTrue((self.views / "api-refactor" / "REVIEW.md").exists())
        self.assertEqual(verify_integrity(self.store.c), "ok")

    def test_blind_mode_isolation_and_atomic_reveal(self) -> None:
        self._create_blind()
        # Non-brief writes before owner posts brief are rejected (prevents permanent BRIEF_LOCKED)
        with self.assertRaises(Problem) as ctx:
            self.store.call(
                "codex",
                "topic_checkpoint",
                {
                    "topic_id": "arch-bakeoff",
                    "session_id": "x0",
                    "base_version": 1,
                    "request_id": "early-1",
                    "subject": "proposal",
                    "kind": "proposal",
                    "summary": "Premature answer before brief.",
                    "evidence": "early",
                    "next_step": "wait",
                },
            )
        self.assertEqual(ctx.exception.body["error"], "BRIEF_REQUIRED")

        # Owner posts shared brief before any private answer
        b = self.store.call(
            "claude",
            "topic_checkpoint",
            {
                "topic_id": "arch-bakeoff",
                "session_id": "c1",
                "base_version": 1,
                "request_id": "brief-1",
                "subject": "brief",
                "kind": "brief",
                "summary": "Compare SQLite WAL vs DuckDB for 10GB local logs.",
                "evidence": "prompt v1",
                "next_step": "Each client submits independent proposal.",
            },
        )
        self.assertEqual(b["version"], 2)
        self.assertEqual(b["projection"], "ready")

        # Claude and Codex write private answers on isolated branches
        c_ans = self.store.call(
            "claude",
            "topic_checkpoint",
            {
                "topic_id": "arch-bakeoff",
                "session_id": "c1",
                "base_version": 2,
                "request_id": "ans-c",
                "subject": "proposal",
                "kind": "proposal",
                "summary": "CLAUDE-SECRET-ANSWER: Recommend SQLite WAL.",
                "evidence": "claude-eval",
                "next_step": "Await reveal.",
            },
        )
        self.assertEqual(c_ans["projection"], "private")
        self.assertEqual(c_ans["version"], 3)

        # Brief is now locked
        with self.assertRaises(Problem) as ctx:
            self.store.call(
                "claude",
                "topic_checkpoint",
                {
                    "topic_id": "arch-bakeoff",
                    "session_id": "c1",
                    "base_version": 3,
                    "request_id": "brief-2",
                    "subject": "brief",
                    "kind": "brief",
                    "summary": "Late edit",
                    "evidence": "v2",
                    "next_step": "none",
                },
            )
        self.assertEqual(ctx.exception.body["error"], "BRIEF_LOCKED")

        x_ans = self.store.call(
            "codex",
            "topic_checkpoint",
            {
                "topic_id": "arch-bakeoff",
                "session_id": "x1",
                "base_version": 2,
                "request_id": "ans-x",
                "subject": "proposal",
                "kind": "proposal",
                "summary": "CODEX-SECRET-ANSWER: Recommend DuckDB.",
                "evidence": "codex-eval",
                "next_step": "Await reveal.",
            },
        )
        self.assertEqual(x_ans["projection"], "private")
        self.assertEqual(x_ans["version"], 3)

        # Neither client nor public Markdown view can see the other's secret answer
        codex_view = self.store.call("codex", "topic_read", {"topic_id": "arch-bakeoff", "session_id": "x1"})
        self.assertNotIn("CLAUDE-SECRET-ANSWER", json.dumps(codex_view))
        self.assertIn("CODEX-SECRET-ANSWER", json.dumps(codex_view))

        cursor_view = self.store.call("cursor", "topic_read", {"topic_id": "arch-bakeoff", "session_id": "u1"})
        self.assertEqual(cursor_view["version"], 2)
        self.assertNotIn("SECRET-ANSWER", json.dumps(cursor_view))

        state_md = (self.views / "arch-bakeoff" / "STATE.md").read_text(encoding="utf-8")
        log_md = (self.views / "arch-bakeoff" / "LOG.md").read_text(encoding="utf-8")
        self.assertNotIn("SECRET-ANSWER", state_md)
        self.assertNotIn("SECRET-ANSWER", log_md)
        self.assertEqual(verify_integrity(self.store.c), "ok")

        # Reveal with wrong CAS versions fails
        with self.assertRaises(Problem) as ctx:
            self.store.reveal("arch-bakeoff", {"claude": 2, "codex": 3, "cursor": 2}, "human-ok")
        self.assertEqual(ctx.exception.body["error"], "VERSION_CONFLICT")

        # Reveal with exact versions succeeds and exposes both branches to everyone
        proj = self.store.reveal("arch-bakeoff", {"claude": 3, "codex": 3, "cursor": 2}, "human-ok")
        self.assertEqual(proj, "ready")
        cursor_after = self.store.call(
            "cursor", "topic_read", {"topic_id": "arch-bakeoff", "session_id": "u1", "limit": 10}
        )
        blob = json.dumps(cursor_after)
        self.assertIn("CLAUDE-SECRET-ANSWER", blob)
        self.assertIn("CODEX-SECRET-ANSWER", blob)
        log_after = (self.views / "arch-bakeoff" / "LOG.md").read_text(encoding="utf-8")
        self.assertIn("CLAUDE-SECRET-ANSWER", log_after)
        self.assertIn("CODEX-SECRET-ANSWER", log_after)
        self.assertEqual(verify_integrity(self.store.c), "ok")

    def test_no_render_pending_and_recovery_flush(self) -> None:
        self._create_parallel()
        # With can_render=False, views_dir is untouched and projection='pending'
        res = self.store.call(
            "codex",
            "topic_checkpoint",
            {
                "topic_id": "api-refactor",
                "session_id": "x1",
                "base_version": 1,
                "request_id": "nr-1",
                "subject": "setup",
                "kind": "progress",
                "summary": "Sandboxed client wrote checkpoint.",
                "evidence": "local run",
                "next_step": "Render later.",
            },
            can_render=False,
        )
        self.assertEqual(res["projection"], "pending")
        self.assertFalse(self.views.exists())

        # Next render-capable client read flushes cleanly
        r2 = self.store.call(
            "claude",
            "topic_read",
            {"topic_id": "api-refactor", "session_id": "c1"},
            can_render=True,
        )
        self.assertEqual(r2["projection"], "ready")
        self.assertIn("Sandboxed client wrote checkpoint.", (self.views / "api-refactor" / "LOG.md").read_text(encoding="utf-8"))

    def test_immutable_events_trigger_and_foreign_file_guard(self) -> None:
        self._create_parallel()
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.c.execute("UPDATE events SET summary='tampered'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.c.execute("DELETE FROM events")

        # Foreign unmanaged file in views_dir must never be silently overwritten
        topic_dir = self.views / "api-refactor"
        topic_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        (topic_dir / "STATE.md").write_text("# Handwritten notes\n", encoding="utf-8")
        self.assertEqual(self.store.flush(force=True), "pending")
        self.assertEqual((topic_dir / "STATE.md").read_text(encoding="utf-8"), "# Handwritten notes\n")

    def test_mcp_stdio_protocol_end_to_end(self) -> None:
        self._create_parallel()
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "topic_list", "arguments": {}},
            },
        ]
        stdin_buf = io.BytesIO(("\n".join(dump_json(m) for m in messages) + "\n").encode("utf-8"))
        stdout_buf = io.BytesIO()
        serve(self.store, "claude", stdin_buf, stdout_buf, can_render=True)
        lines = [json.loads(line) for line in stdout_buf.getvalue().decode("utf-8").splitlines()]
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "topicboard")
        self.assertEqual({item["name"] for item in lines[1]["result"]["tools"]}, {
            "topic_list", "topic_read", "topic_handoff", "topic_checkpoint", "topic_assign", "topic_close",
        })
        payload = json.loads(lines[2]["result"]["content"][0]["text"])
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["topics"][0]["topic_id"], "api-refactor")

    def test_cli_end_to_end_lifecycle(self) -> None:
        env = {**os.environ, "PYTHONPATH": str(SRC)}
        d_dir = str(self.base / "cli_data")
        v_dir = str(self.base / "cli_views")

        def run_cli(*args: str) -> dict:
            proc = subprocess.run(
                [sys.executable, "-m", "topicboard", *args],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            return json.loads(proc.stdout)

        init_out = run_cli(
            "init",
            "--data-dir", d_dir,
            "--views-dir", v_dir,
            "--clients", "claude,codex",
            "--lang", "zh",
            "--with-example",
        )
        self.assertTrue(init_out["ok"])
        self.assertEqual(init_out["projection"], "ready")
        self.assertIn("共享主题", (Path(v_dir) / "INDEX.md").read_text(encoding="utf-8"))

        create_out = run_cli(
            "create", "deploy-check",
            "--data-dir", d_dir,
            "--title", "Deploy Check",
            "--goal", "Verify release checklist.",
            "--scope", "Staging only.",
            "--mode", "blind",
            "--owner", "claude",
            "--members", "claude,codex",
        )
        self.assertTrue(create_out["ok"])

        show_out = run_cli("show", "deploy-check", "--data-dir", d_dir)
        self.assertEqual(show_out["branches"]["claude"], 1)
        self.assertEqual(show_out["branches"]["codex"], 1)

        backup_out = run_cli("backup", "--data-dir", d_dir)
        self.assertTrue(Path(backup_out["backup"]).exists())

        reveal_out = run_cli(
            "reveal", "deploy-check",
            "--data-dir", d_dir,
            "--approval-ref", "release-mgr-ok",
            "--confirm-current",
        )
        self.assertTrue(reveal_out["ok"])

        status_out = run_cli("status", "--data-dir", d_dir)
        self.assertEqual(status_out["integrity"], "ok")

        # Verify backup left zero orphan -shm/-wal/.partial files
        backups = list((Path(d_dir) / "backups").iterdir())
        self.assertTrue(all(p.name.endswith(".sqlite3") for p in backups))

        # Verify snippet outputs valid JSON, TOML, and Claude CLI forms
        snip_json = subprocess.run(
            [sys.executable, "-m", "topicboard", "snippet", "--client", "cursor", "--format", "json"],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        parsed = json.loads(snip_json)
        self.assertTrue(Path(parsed["mcpServers"]["topicboard"]["command"]).is_absolute())

        snip_claude = subprocess.run(
            [sys.executable, "-m", "topicboard", "snippet", "--client", "claude", "--format", "claude"],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertIn("claude mcp add topicboard", snip_claude)

    def test_uninitialized_error_and_unsafe_views_diagnostics(self) -> None:
        missing_data = self.base / "never-inited"
        with self.assertRaises(Problem) as ctx:
            Store(missing_data, self.views, initialize=False)
        self.assertEqual(ctx.exception.body["error"], "NOT_INITIALIZED")

        # Pre-existing 0755 views dir must make `init` return ok=False and exit 2 with stderr hint
        env = {**os.environ, "PYTHONPATH": str(SRC)}
        d_dir = self.base / "bad_v_data"
        v_dir = self.base / "bad_v_views"
        v_dir.mkdir(mode=0o755)
        os.chmod(v_dir, 0o755)
        proc = subprocess.run(
            [sys.executable, "-m", "topicboard", "init", "--data-dir", str(d_dir), "--views-dir", str(v_dir)],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 2)
        out = json.loads(proc.stdout)
        self.assertFalse(out["ok"])
        self.assertEqual(out["projection"], "pending")
        self.assertIn("UNSAFE_DIRECTORY", proc.stderr)

    def test_failed_reveal_does_not_create_backup_and_assignment_renders_above_brief(self) -> None:
        # Reveal with bad version must not create an extra backup
        env = {**os.environ, "PYTHONPATH": str(SRC)}
        d_dir = str(self.base / "rev_data")
        v_dir = str(self.base / "rev_views")
        subprocess.run(
            [sys.executable, "-m", "topicboard", "init", "--data-dir", d_dir, "--views-dir", v_dir],
            env=env,
            capture_output=True,
            check=True,
        )
        subprocess.run(
            [
                sys.executable, "-m", "topicboard", "create", "b1",
                "--data-dir", d_dir, "--title", "Blind 1", "--goal", "G", "--scope", "S",
                "--mode", "blind", "--owner", "claude", "--members", "claude,codex",
            ],
            env=env,
            capture_output=True,
            check=True,
        )
        proc = subprocess.run(
            [
                sys.executable, "-m", "topicboard", "reveal", "b1",
                "--data-dir", d_dir, "--approval-ref", "ok", "--versions", '{"claude":99,"codex":1}',
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("VERSION_CONFLICT", proc.stderr)
        self.assertFalse((Path(d_dir) / "backups").exists())

        # Assignment in STATE.md appears before Shared Brief section after reveal
        self._create_blind("order-check", members=("claude", "codex"))
        self.store.call(
            "claude",
            "topic_checkpoint",
            {
                "topic_id": "order-check",
                "session_id": "c1",
                "base_version": 1,
                "request_id": "b-1",
                "subject": "brief",
                "kind": "brief",
                "summary": "Brief body",
                "evidence": "v1",
                "next_step": "go",
            },
        )
        self.store.reveal("order-check", {"claude": 2, "codex": 2}, "ok")
        self.store.call(
            "claude",
            "topic_assign",
            {
                "topic_id": "order-check",
                "session_id": "c1",
                "base_version": 3,
                "request_id": "a-1",
                "subject": "follow-up",
                "assignee": "codex",
                "summary": "Codex follows up.",
                "evidence": "owner",
            },
        )
        state_md = (self.views / "order-check" / "STATE.md").read_text(encoding="utf-8")
        self.assertLess(state_md.index("follow-up"), state_md.index("## Shared Brief"))

    def test_store_open_reads_views_lang_tz_from_config(self) -> None:
        # A board initialized with explicit settings must reopen the same way
        # from its data directory alone; otherwise library callers silently
        # render English views into the default folder.
        settings = load_settings(
            data_dir=self.data, views_dir=self.views, clients="claude,codex",
            lang="zh", tz="utc",
        )
        write_config(settings)
        opened = Store.open(self.data)
        try:
            self.assertEqual(opened.views, self.views.resolve())
            self.assertEqual(opened.lang, "zh")
            self.assertEqual(opened.tz, "utc")
        finally:
            opened.close()

    def test_store_open_without_config_uses_default_views(self) -> None:
        # Store(initialize=True) writes no config.json; open() must still work
        # for such a board and fall back to the same defaults the CLI uses.
        opened = Store.open(self.data)
        try:
            self.assertEqual(opened.views, default_views_dir().resolve())
            self.assertEqual(opened.lang, "en")
            self.assertEqual(opened.tz, "local")
        finally:
            opened.close()

    def test_replayed_checkpoint_keeps_conflict_flag(self) -> None:
        self._create_parallel()
        req = {
            "topic_id": "api-refactor", "session_id": "c1", "base_version": 1,
            "request_id": "r-1", "subject": "metric", "kind": "verified",
            "summary": "p99 is 18ms", "evidence": "bench #1", "next_step": "review",
        }
        self.assertFalse(self.store.call("claude", "topic_checkpoint", req)["conflict"])
        other_req = {**req, "session_id": "x1", "base_version": 2, "request_id": "r-2", "summary": "p99 is 22ms"}
        first_write = self.store.call("codex", "topic_checkpoint", other_req)
        self.assertTrue(first_write["conflict"])
        replay = self.store.call("codex", "topic_checkpoint", other_req)
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["conflict"], first_write["conflict"])


if __name__ == "__main__":
    unittest.main()
