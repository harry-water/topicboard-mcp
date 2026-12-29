"""Run the embedding example in a subprocess, like the other demos."""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"


class EmbedExampleTests(unittest.TestCase):
    def test_embed_example_runs(self) -> None:
        env = dict(
            HOME=str(Path.home()),
            PYTHONPATH=str(SRC),
            PYTHONUTF8="1",
            PATH=os.environ.get("PATH", os.defpath),
        )
        if os.name == "nt":
            env.update(USERPROFILE=os.environ.get("USERPROFILE", str(Path.home())),
                       LOCALAPPDATA=os.environ.get("LOCALAPPDATA", ""),
                       SYSTEMROOT=os.environ["SYSTEMROOT"])
        run = subprocess.run(
            [sys.executable, "-B", str(ROOT / "examples" / "embed.py")],
            capture_output=True, text=True, env=env, timeout=60,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("worker wrote version=2 replayed=False", run.stdout)
        self.assertIn("VERSION_CONFLICT", run.stdout)
        self.assertIn("rendered view contains worker checkpoint", run.stdout)


if __name__ == "__main__":
    unittest.main()
