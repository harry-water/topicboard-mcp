"""Windows release tests. All writes stay in freshly created scratch folders."""
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from topicboard.policy import Problem
from topicboard.storage import Store


@unittest.skipUnless(os.name == "nt", "Windows only")
class WindowsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="接力 工作 ")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.db = Store(self.base/"data", self.base/"views", initialize=True)
        self.addCleanup(self.db.close)

    def create(self, topic):
        self.db.create(topic, "测试", "核对", "虚构", "project", "relay", "shared",
                       "doubao", "启动", "样例", "读取", ["doubao", "qwenwork"])

    def test_reserved_names_and_backup(self):
        ids = ("con", "aux.txt", "prn", "trial.", "trial", "com1")
        for label in ids:
            self.create(label)
        self.assertEqual(self.db.flush(force=True), "ready")
        self.assertEqual(len(list(self.db.views.glob("*/STATE.md"))), len(ids))
        saved = self.db.backup()
        with sqlite3.connect(saved.as_uri()+"?mode=ro", uri=True) as restored:
            self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(set(restored.execute("SELECT topic_id,version FROM topics")),
                             {(label, 1) for label in ids})
        restored.close()

    def test_reject_foreign_acl_and_junction(self):
        from topicboard.winfiles import _matches, local_path, verify
        self.assertFalse(_matches("O:LAD:P(A;OICI;FA;;;LA)(A;OICI;FA;;;WD)", "LA", True))
        self.assertFalse(_matches("O:LAD:P(A;;FA;;;LA)(A;;FA;;;SY)", "LA", True))
        public = self.base/"other"
        public.mkdir()
        with self.assertRaises(Problem):
            verify(public, directory=True)
        j = self.base/"link"
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(j), str(self.db.data)],
                       capture_output=True, check=True)
        try:
            with self.assertRaises(Problem):
                local_path(j/"new")
        finally:
            j.rmdir()

    def test_recover_readonly_view(self):
        self.create("test")
        self.assertEqual(self.db.flush(force=True), "ready")
        dest = self.db.views/"test"/"STATE.md"
        with patch("topicboard.winfiles.os.replace", side_effect=PermissionError("locked")):
            self.assertEqual(self.db.flush(force=True), "pending")
        self.assertTrue(dest.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)
        self.assertEqual(self.db.flush(force=True), "ready")
        self.assertFalse(list(self.db.views.rglob(".pending-*")))
