"""Cross-platform and Windows-focused regression tests."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from topicboard.config import Settings
from topicboard.doctor import _check_file
from topicboard.renderer import save_managed
from topicboard.server import dump_json, serve
from topicboard.storage import Store


class CrossPlatformTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.data = self.base / "data"
        self.views = self.base / "views"
        self.store = Store(self.data, self.views, initialize=True)
        self.addCleanup(self.store.close)
        self.store.create(
            "win-check",
            "Cross-Platform Check",
            "Verify Windows compatibility",
            "Unit tests",
            "technical",
            "relay",
            "shared",
            "codex",
            "Opened",
            "unit-test",
            "Run checks",
            ["codex", "antigravity"],
        )

    def test_save_managed_repeated_overwrite_and_backup_cleanup(self) -> None:
        folder = self.views / "managed"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        save_managed(folder, "STATE.md", "first revision")
        save_managed(folder, "STATE.md", "second revision")
        self.assertIn("second revision", (folder / "STATE.md").read_text(encoding="utf-8"))

        backup_path = self.store.backup()
        self.assertTrue(backup_path.is_file())
        self.assertEqual(backup_path.suffix, ".sqlite3")

    def test_mcp_stdio_accepts_crlf_frames(self) -> None:
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "topic_list", "arguments": {}}},
        ]
        stdin_buf = io.BytesIO(("\r\n".join(dump_json(m) for m in messages) + "\r\n").encode("utf-8"))
        stdout_buf = io.BytesIO()
        serve(self.store, "codex", stdin_buf, stdout_buf, can_render=True)
        lines = [json.loads(line) for line in stdout_buf.getvalue().decode("utf-8").splitlines()]
        self.assertEqual(len(lines), 2)
        payload = json.loads(lines[1]["result"]["content"][0]["text"])
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["topics"][0]["topic_id"], "win-check")

    def test_doctor_accepts_windows_exe_launchers(self) -> None:
        settings = Settings(
            data_dir=self.data,
            views_dir=self.views,
            clients=("codex", "antigravity"),
        )
        bin_dir = self.base / "Scripts"
        bin_dir.mkdir()
        common_args = [
            "--client", "codex",
            "--data-dir", str(self.data),
            "--views-dir", str(self.views),
        ]
        cases = [
            ("topicboard-mcp.exe", common_args),
            ("TopicBoard-MCP.EXE", common_args),
            ("uvx.exe", ["topicboard-mcp", *common_args]),
            ("python.exe", ["-m", "topicboard", "mcp", *common_args]),
            ("python3.12.exe", ["-m", "topicboard", "mcp", *common_args]),
        ]
        cfg = self.base / "mcp_config.json"
        for exe_name, args in cases:
            exe = bin_dir / exe_name
            exe.write_bytes(b"")
            exe.chmod(0o700)
            cfg.write_text(
                json.dumps({"mcpServers": {"topicboard": {"command": str(exe), "args": args}}}),
                encoding="utf-8",
            )
            with patch("topicboard.doctor.os.name", "nt"), patch("topicboard.doctor.os.access", return_value=True):
                result = _check_file(settings, "codex", cfg)
            self.assertTrue(result["ok"], (exe_name, result))

        # Unknown .exe launcher must still be rejected
        bad_exe = bin_dir / "python-other.exe"
        bad_exe.write_bytes(b"")
        bad_exe.chmod(0o700)
        cfg.write_text(
            json.dumps({"mcpServers": {"topicboard": {"command": str(bad_exe), "args": common_args}}}),
            encoding="utf-8",
        )
        with patch("topicboard.doctor.os.name", "nt"), patch("topicboard.doctor.os.access", return_value=True):
            bad_result = _check_file(settings, "codex", cfg)
        self.assertFalse(bad_result["ok"])
        self.assertEqual(bad_result["error"], "CHECK_LAUNCHER")

        # UTF-8 with BOM (commonly produced by Windows PowerShell / Notepad) must parse cleanly
        bom_cfg = self.base / "bom_mcp_config.json"
        bom_exe = bin_dir / "topicboard-mcp.exe"
        bom_cfg.write_text(
            json.dumps({"mcpServers": {"topicboard": {"command": str(bom_exe), "args": common_args}}}),
            encoding="utf-8-sig",
        )
        with patch("topicboard.doctor.os.name", "nt"), patch("topicboard.doctor.os.access", return_value=True):
            bom_result = _check_file(settings, "codex", bom_cfg)
        self.assertTrue(bom_result["ok"], bom_result)


if __name__ == "__main__":
    unittest.main()
