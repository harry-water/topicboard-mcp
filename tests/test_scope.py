import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from argparse import Namespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from topicboard.scope import Scope
from topicboard.server import serve
from topicboard.policy import Problem, TOOLS
from topicboard.storage import Store


class ScopeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.db = Store(root / "data", root / "views", initialize=True)
        self.addCleanup(self.db.close)
        for topic in ("trial", "excluded"):
            self.db.create(topic, "short", "goal", "scope", "project", "relay", "shared",
                           "lead", "start", "test", "read", ["lead", "workbuddy"])
        self.read = dict(topic_id="trial", session_id="reader")
        self.write = dict(**self.read, kind="progress", subject="note", request_id="one",
                          base_version=1, summary="sample", evidence="synthetic", next_step="review")

    def rpc(self, scope, name, args):
        def frame(i, method, **kw):
            obj = dict(jsonrpc="2.0", method=method, params=kw)
            if i:
                obj["id"] = i
            return (json.dumps(obj) + "\n").encode()
        incoming = frame(1, "initialize", protocolVersion="2025-11-25")
        incoming += frame(0, "notifications/initialized") + frame(2, "tools/list")
        incoming += frame(3, "tools/call", name=name, arguments=args)
        out = io.BytesIO()
        serve(self.db, "workbuddy", io.BytesIO(incoming), out, scope=scope)
        _, tools, reply = map(json.loads, out.getvalue().splitlines())
        self.names = [t["name"] for t in tools["result"]["tools"]]
        if "error" in reply:
            return reply["error"]["code"]
        return json.loads(reply["result"]["content"][0]["text"])

    def test_readonly_discovery_and_enforcement(self):
        pin = Scope("trial")
        self.assertEqual(self.rpc(pin, "topic_read", self.read)["version"], 1)
        self.assertEqual(self.names, ["topic_read"])
        for t in ("topic_checkpoint", "topic_list", "topic_handoff", "topic_close", "topic_assign"):
            self.assertEqual(self.rpc(pin, t, self.write), -32602)
        self.assertFalse(self.rpc(pin, "topic_read", dict(self.read, topic_id="excluded"))["ok"])
        self.assertFalse(self.rpc(pin, "topic_read", dict(self.read, use_cursor=True))["ok"])
        with self.db.tx(write=False) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM client_cursors").fetchone()[0], 0)
        self.assertEqual(len(TOOLS), 6)

    def test_scoped_checkpoint(self):
        pin = Scope("trial", "checkpoint")
        self.assertFalse(self.rpc(pin, "topic_checkpoint", dict(self.write, topic_id="excluded"))["ok"])
        self.assertFalse(self.rpc(pin, "topic_checkpoint", dict(self.write, kind="decision"))["ok"])
        self.assertEqual(self.rpc(pin, "topic_checkpoint", self.write)["version"], 2)
        self.assertEqual(self.names, ["topic_read", "topic_checkpoint"])
        self.assertEqual(self.rpc(pin, "topic_close", self.write), -32602)

    def test_fail_closed(self):
        for args in [dict(topic="../x"), dict(topic=""), dict(topic="t", access="admin"),
                     dict(app="workbuddy"), dict(receipts=True), dict(access="read")]:
            with self.assertRaises(Problem):
                Scope.from_args(Namespace(**args))
