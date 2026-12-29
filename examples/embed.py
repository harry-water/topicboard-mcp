#!/usr/bin/env python3
"""Embedding TopicBoard in one long-lived process (e.g. a shared MCP server).

The bundled server starts one process per client, so the client identity is
taken from argv. When several agents are served by ONE process, open a Store
per call and pass the acting client explicitly to `Store.call(...)`.

Demonstrates:
  1. One process serving several client identities on one board
  2. A short-lived Store per call (safe from worker threads)
  3. Optimistic locking between two identities
  4. Idempotent replay of the same request_id
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from topicboard.policy import Problem
from topicboard.storage import Store


def call(data: Path, views: Path, client: str, tool: str, **args):
    """Open a Store, make one call, close it. Cheap and thread-safe."""
    store = Store(data, views, lang="en", tz="utc")
    try:
        return store.call(client, tool, args)
    finally:
        store.close()


def main() -> None:
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="topicboard-embed-") as tmp:
        base = Path(tmp)
        data, views = base / "data", base / "views"
        init = Store(data, views, initialize=True, lang="en", tz="utc")
        try:
            init.create(
                topic_id="embed-demo",
                title="Shared Process Demo",
                goal="Show one process serving two agent identities.",
                scope="Local sandbox topic only.",
                template="technical",
                mode="parallel",
                visibility="shared",
                owner="planner",
                summary="Opened topic.",
                evidence="examples/embed.py",
                next_step="Have a worker post a checkpoint.",
                members=("planner", "worker"),
            )
        finally:
            init.close()

        read = call(data, views, "planner", "topic_read",
                    topic_id="embed-demo", session_id="planner-1")
        print(f"planner read version={read['version']} projection={read['projection']}")

        args = dict(
            topic_id="embed-demo", session_id="worker-1", base_version=1,
            request_id="w-1", subject="build", kind="verified",
            summary="Worker finished the local build.", evidence="pytest run #1",
            next_step="Planner reviews the result.",
        )
        first = call(data, views, "worker", "topic_checkpoint", **args)
        print(f"worker wrote version={first['version']} replayed={first['replayed']}")

        # Same request_id and payload -> replayed, version unchanged.
        again = call(data, views, "worker", "topic_checkpoint", **args)
        print(f"worker retry version={again['version']} replayed={again['replayed']}")

        # Another identity still holds the old version -> VERSION_CONFLICT.
        try:
            call(data, views, "planner", "topic_checkpoint",
                 topic_id="embed-demo", session_id="planner-1", base_version=1,
                 request_id="p-1", subject="build", kind="progress",
                 summary="Stale write.", evidence="none", next_step="Re-read.")
        except Problem as exc:
            print(f"stale write blocked -> {exc.body['error']}")

        # Reads are also per-identity: planner sees the worker's checkpoint.
        seen = call(data, views, "planner", "topic_read",
                    topic_id="embed-demo", session_id="planner-1", since_version=1)
        print(f"planner delta events={len(seen['events'])} version={seen['version']}")
        state = (views / "embed-demo" / "STATE.md").read_text(encoding="utf-8")
        if "Worker finished the local build." not in state:
            raise RuntimeError("Rendered STATE.md is missing the worker checkpoint")
        print("rendered view contains worker checkpoint")


if __name__ == "__main__":
    main()
