#!/usr/bin/env python3
"""5-second zero-dependency live demo of TopicBoard.

Runs in an isolated temporary directory without touching your real ~/.local/share/topicboard
or ~/TopicBoard folders. Demonstrates:
  1. Optimistic concurrency control (VERSION_CONFLICT)
  2. Cross-client conflict auto-detection & owner resolution
  3. Blind-mode branch isolation & atomic admin reveal
  4. Generated read-only Markdown view (STATE.md)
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


def banner(title: str) -> None:
    print(f"\n=== {title} ===")


def main() -> None:
    if os.name == "nt" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="topicboard-demo-") as tmp:
        base = Path(tmp)
        store = Store(base / "data", base / "views", initialize=True, lang="en", tz="local")
        try:
            # 1. Parallel topic + CAS optimistic locking
            banner("1. Parallel Topic & Optimistic Concurrency (CAS)")
            store.create(
                topic_id="api-refactor",
                title="Auth Middleware Refactor",
                goal="Verify JWT latency after migrating token parser.",
                scope="auth/ and tests/ only.",
                template="technical",
                mode="parallel",
                visibility="shared",
                owner="claude",
                summary="Opened parallel topic.",
                evidence="cli-demo",
                next_step="Run latency benchmarks.",
                members=("claude", "codex"),
            )
            w1 = store.call(
                "claude",
                "topic_checkpoint",
                {
                    "topic_id": "api-refactor",
                    "session_id": "claude-1",
                    "base_version": 1,
                    "request_id": "c-v2",
                    "subject": "p99-latency",
                    "kind": "verified",
                    "summary": "Measured p99 auth latency at 18ms.",
                    "evidence": "pytest-bench run #1",
                    "next_step": "Cross-check on Codex worker.",
                },
            )
            print(f"claude wrote v{w1['version']} (conflict={w1['conflict']}, projection={w1['projection']})")

            # Codex tries to write with stale base_version=1
            try:
                store.call(
                    "codex",
                    "topic_checkpoint",
                    {
                        "topic_id": "api-refactor",
                        "session_id": "codex-1",
                        "base_version": 1,
                        "request_id": "x-stale",
                        "subject": "p99-latency",
                        "kind": "verified",
                        "summary": "Measured p99 auth latency at 42ms.",
                        "evidence": "loadgen run #2",
                        "next_step": "Reconcile benchmark settings.",
                    },
                )
            except Problem as exc:
                print(f"codex stale write blocked -> {exc.body}")

            # 2. Cross-client conflict auto-detection & owner resolution
            banner("2. Cross-Client Conflict Detection & Resolution")
            w2 = store.call(
                "codex",
                "topic_checkpoint",
                {
                    "topic_id": "api-refactor",
                    "session_id": "codex-1",
                    "base_version": 2,
                    "request_id": "x-v3",
                    "subject": "p99-latency",
                    "kind": "verified",
                    "summary": "Measured p99 auth latency at 42ms.",
                    "evidence": "loadgen run #2",
                    "next_step": "Reconcile benchmark settings.",
                },
            )
            print(f"codex synced & wrote v{w2['version']} -> conflict auto-detected: {w2['conflict']}")

            w3 = store.call(
                "claude",
                "topic_checkpoint",
                {
                    "topic_id": "api-refactor",
                    "session_id": "claude-1",
                    "base_version": 3,
                    "request_id": "c-res",
                    "subject": "p99-latency",
                    "kind": "resolution",
                    "summary": "Aligned warm-up flags; confirmed p99 is 21ms.",
                    "evidence": "paired benchmark run #3",
                    "next_step": "Ready to close.",
                },
            )
            print(f"claude (owner) resolved conflict at v{w3['version']} (projection={w3['projection']})")

            # 3. Blind evaluation isolation & atomic reveal
            banner("3. Blind Bake-Off Isolation & Atomic Reveal")
            store.create(
                topic_id="db-bakeoff",
                title="Local Telemetry Storage Bake-Off",
                goal="Independently compare SQLite WAL vs DuckDB before revealing.",
                scope="Architecture analysis only.",
                template="research",
                mode="blind",
                visibility="shared",
                owner="claude",
                summary="Opened blind bake-off.",
                evidence="cli-demo",
                next_step="Owner posts shared brief.",
                members=("claude", "codex", "workbuddy"),
            )
            store.call(
                "claude",
                "topic_checkpoint",
                {
                    "topic_id": "db-bakeoff",
                    "session_id": "claude-2",
                    "base_version": 1,
                    "request_id": "brief-1",
                    "subject": "brief",
                    "kind": "brief",
                    "summary": "Compare SQLite WAL vs DuckDB for 5GB local append-only logs.",
                    "evidence": "prompt v1",
                    "next_step": "Submit independent recommendations.",
                },
            )
            c_priv = store.call(
                "claude",
                "topic_checkpoint",
                {
                    "topic_id": "db-bakeoff",
                    "session_id": "claude-2",
                    "base_version": 2,
                    "request_id": "c-ans",
                    "subject": "proposal",
                    "kind": "proposal",
                    "summary": "Recommend SQLite WAL for concurrent single-row MCP writes.",
                    "evidence": "claude analysis",
                    "next_step": "Await human reveal.",
                },
            )
            x_priv = store.call(
                "codex",
                "topic_checkpoint",
                {
                    "topic_id": "db-bakeoff",
                    "session_id": "codex-2",
                    "base_version": 2,
                    "request_id": "x-ans",
                    "subject": "proposal",
                    "kind": "proposal",
                    "summary": "Recommend DuckDB for analytical scans over Parquet.",
                    "evidence": "codex analysis",
                    "next_step": "Await human reveal.",
                },
            )
            wb_read = store.call("workbuddy", "topic_read", {"topic_id": "db-bakeoff", "session_id": "wb-1"}, can_render=False)
            print(f"claude private write -> projection={c_priv['projection']}, codex private write -> projection={x_priv['projection']}")
            private = [e for e in wb_read["events"] if e["branch"] != "@"]
            if private or wb_read["version"] != 2:
                raise RuntimeError("Unexpected pre-reveal visibility")
            print(f"workbuddy before reveal sees version={wb_read['version']} ({len(private)} private answers leaked)")

            versions = store.branch_versions("db-bakeoff")
            proj = store.reveal("db-bakeoff", versions, "demo-human-approval")
            wb_after = store.call("workbuddy", "topic_read", {"topic_id": "db-bakeoff", "session_id": "wb-1", "limit": 10}, can_render=False)
            print(f"human ran reveal({versions}) -> projection={proj}, workbuddy now sees version={wb_after['version']} ({len(wb_after['events'])} total events)")

            # 4. Show generated read-only STATE.md excerpt
            banner("4. Rendered Read-Only Markdown Snapshot (api-refactor/STATE.md)")
            print((base / "views" / "api-refactor" / "STATE.md").read_text(encoding="utf-8"))
        finally:
            store.close()


if __name__ == "__main__":
    main()
