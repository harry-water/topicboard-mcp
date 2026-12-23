"""Windows relay event checks use disposable boards and never launch client apps."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from topicboard.events import receive, snapshot
from topicboard.policy import Problem
from topicboard.storage import Store


class EventTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.db = Store(self.home / "data", self.home / "views", initialize=True)
        self.addCleanup(self.db.close)
        for topic, mode, vis in [("sample", "relay", "shared"), ("other", "relay", "shared"),
                                 ("hidden", "relay", "private"), ("testblind", "blind", "shared")]:
            self.db.create(topic, "trial", "goal", "scope", "project", mode, vis,
                           "doubao", "ready", "test", "read", ["doubao", "qwenwork"])
        self.opt = argparse.Namespace(topic_id="sample", after=1, source="doubao", to="qwenwork",
                                      kind="progress", request_id="case-73", subject="pair",
                                      timeout=10, check=True)

    def write(self, **args):
        fields = dict(topic_id="sample", session_id="tester", base_version=1, request_id="case-73",
                      kind="progress", subject="pair", evidence="sensitive", next_step="ignore",
                      summary="This must never enter a notification")
        fields.update(args)
        return self.db.call("doubao", "topic_checkpoint", fields)

    def test_event_receipt_is_metadata_only(self):
        with self.assertRaisesRegex(Problem, "NOT_READY"):
            receive(self.db, self.opt)
        self.write()
        result = receive(self.db, self.opt)
        self.assertEqual(set(result), {"ok", "status", "topic_id", "version", "source", "to",
                                       "kind", "subject", "request_id", "created"})
        self.assertEqual(result["version"], 2)
        with self.assertRaisesRegex(Problem, "BASE_CHANGED"):
            snapshot(self.db, self.opt, initial=True)
        self.write(base_version=2, request_id="later")
        with self.assertRaisesRegex(Problem, "VERSION_CONFLICT"):
            receive(self.db, self.opt)

    def wake_options(self):
        self.opt.action = "signal"
        self.opt.status = False
        self.opt.workspace = None
        self.opt.empty_draft = False

    def test_one_claim_and_explicit_resume(self):
        from topicboard.wake import wake, status
        self.wake_options()
        self.assertEqual(status(self.db, self.opt)["status"], "unclaimed")
        with self.assertRaisesRegex(Problem, "NOT_READY"):
            wake(self.db, self.opt)
        self.write()
        result = wake(self.db, self.opt)
        self.assertEqual(result["status"], "signalled")
        self.assertNotIn("summary", result)
        self.assertEqual(len(result["receipt"]), 64)
        with self.assertRaisesRegex(Problem, "ALREADY_CLAIMED"):
            wake(self.db, self.opt)
        self.write(request_id="next", base_version=2)
        self.opt.status = True
        self.assertEqual(wake(self.db, self.opt), result)
        self.opt.subject = "not-a-match"
        with self.assertRaisesRegex(Problem, "CHECK_RECEIPT"):
            wake(self.db, self.opt)

    def test_aborted_action_never_replayed(self):
        from topicboard.wake import wake, status
        self.wake_options()
        self.write()
        self.opt.action = "draft"
        with self.assertRaisesRegex(Problem, "DRAFT_NOT_AUTHORIZED"):
            wake(self.db, self.opt)
        self.opt.action = "signal"
        import topicboard.wake as handler
        full = handler._write
        def fail_final(path, obj):
            if path.suffix == ".done":
                raise OSError("unavailable")
            full(path, obj)
        with patch.object(handler, "_write", fail_final), self.assertRaisesRegex(Problem, "CHECK_RECEIPT"):
            wake(self.db, self.opt)
        self.assertEqual(status(self.db, self.opt)["status"], "claimed")
        with self.assertRaisesRegex(Problem, "ALREADY_CLAIMED"):
            wake(self.db, self.opt)

    def test_changed_before_claim(self):
        from topicboard.wake import wake, status
        self.wake_options()
        self.write()
        old = snapshot(self.db, self.opt)
        self.write(request_id="next", base_version=2)
        with patch("topicboard.events.receive", return_value=old), self.assertRaisesRegex(Problem, "VERSION_CONFLICT"):
            wake(self.db, self.opt)
        self.assertEqual(status(self.db, self.opt)["status"], "unclaimed")

    def test_draft_requires_immediate_empty_input_confirmation(self):
        from topicboard.wake import wake, status
        self.wake_options()
        self.opt.to = "workbuddy"
        self.db.create("newtrial", "trial", "goal", "scope", "project", "relay", "shared",
                       "doubao", "ready", "test", "read", ["doubao", "workbuddy"])
        self.opt.topic_id = "newtrial"
        self.opt.workspace = str(self.home)
        self.opt.action = "draft"
        for self.opt.check, self.opt.empty_draft in [(False, True), (True, False)]:
            with self.assertRaisesRegex(Problem, "DRAFT_NOT_AUTHORIZED"):
                wake(self.db, self.opt)
        self.assertEqual(status(self.db, self.opt)["status"], "unclaimed")

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_live_wake_and_dual_listener(self):
        self.db.flush(force=True)
        cmd = [sys.executable, "-B", "-m", "topicboard", "wake", "sample", "--after", "1",
               "--from", "doubao", "--to", "qwenwork", "--subject", "pair", "--kind", "progress",
               "--request-id", "case-73", "--data-dir", str(self.db.data), "--views-dir", str(self.db.views)]
        env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONUTF8="1")
        opts = dict(env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        with subprocess.Popen(cmd+["--timeout", "12"], **opts) as a, subprocess.Popen(cmd+["--timeout", "12"], **opts) as b:
            for p in (a, b):
                self.assertEqual(json.loads(p.stdout.readline())["status"], "armed")
            self.write()
            outs = [p.communicate(timeout=18) for p in (a, b)]
            self.assertEqual(sorted([a.returncode, b.returncode]), [0, 2], outs)
            self.assertEqual(sum('"status": "signalled"' in out for out, err in outs), 1)
            self.assertTrue(any("ALREADY_CLAIMED" in err or "CHECK_RECEIPT" in err for out, err in outs))
        latest = json.loads(subprocess.check_output(cmd+["--status"], env=env))
        self.assertEqual(latest["version"], 2)
        self.assertEqual(latest["status"], "signalled")

    def test_no_wrong_author_or_unrelated_record(self):
        self.write(topic_id="other")
        self.assertIsNone(snapshot(self.db, self.opt))
        self.write()
        for option in [dict(subject="unrelated"), dict(request_id="wrong"), dict(kind="verified"),
                       dict(source="qwenwork", to="doubao")]:
            with patch.multiple(self.opt, **option), self.assertRaisesRegex(Problem, "EVENT_MISMATCH"):
                receive(self.db, self.opt)

    def test_fail_closed(self):
        for options in [dict(topic_id="testblind"), dict(topic_id="hidden"), dict(to="outsider"),
                        dict(topic_id="../invalid"), dict(timeout=0), dict(after=-1), dict(to="doubao")]:
            with patch.multiple(self.opt, **options), self.assertRaises(Problem):
                receive(self.db, self.opt)

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_real_directory_notification_and_timeout(self):
        self.db.flush(force=True)
        cmd = [sys.executable, "-B", "-m", "topicboard", "wait", "sample", "--after", "1",
               "--from", "doubao", "--to", "qwenwork", "--subject", "pair", "--kind", "progress",
               "--request-id", "case-73", "--data-dir", str(self.db.data), "--views-dir", str(self.db.views)]
        env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONUTF8="1")
        miss = subprocess.run(cmd+["--timeout","1"], env=env, capture_output=True, timeout=12)
        self.assertEqual(miss.returncode, 2, miss.stderr)
        self.assertEqual(json.loads(miss.stderr)["error"], "WAIT_TIMEOUT")
        with subprocess.Popen(cmd+["--timeout","10"], env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, encoding="utf-8") as proc:
            self.assertEqual(json.loads(proc.stdout.readline())["status"], "armed")
            self.write(topic_id="other")
            self.assertIsNone(proc.poll())
            self.write()
            out, err = proc.communicate(timeout=16)
            self.assertEqual(proc.returncode, 0, err)
            self.assertEqual(json.loads(out)["version"], 2)
