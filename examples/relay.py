"""Demonstrate a three-tool handoff with real stdio processes and a disposable board.

Run python3 examples/relay.py from a checkout. With --installed, use the
topicboard and topicboard-mcp executables on PATH instead of the checkout.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from threading import Barrier


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def connect(stack, command, env, label, *flags):
    proc = stack.enter_context(subprocess.Popen(
        [*command, "--client", label, *flags], env=env, cwd=env["HOME"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
    ))
    seq = 0

    def send(method, params=None):
        nonlocal seq
        seq += 1
        msg = dict(jsonrpc="2.0", method=method, params=params or {})
        if not method.startswith("notifications/"):
            msg["id"] = seq
        proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()
        if "id" in msg:
            response = json.loads(proc.stdout.readline())
            require(response.get("id") == seq and "result" in response, str(response))
            return response["result"]

    send("initialize", dict(protocolVersion="2025-11-25", capabilities={},
                            clientInfo=dict(name="relay-demo", version="1")))
    send("notifications/initialized")
    tools = {item["name"] for item in send("tools/list")["tools"]}
    required = {"topic_" + action for action in ("list", "read", "checkpoint", "assign", "close", "handoff")}
    require(required <= tools, "Tool discovery failed")

    def call(tool, **kw):
        if tool != "list":
            kw["topic_id"] = "handoff"
            if tool != "handoff":
                kw["session_id"] = label + "-demo"
        result = send("tools/call", dict(name="topic_" + tool, arguments=kw))
        return json.loads(result["content"][0]["text"])

    return call


def main():
    with tempfile.TemporaryDirectory(prefix="topicboard-relay-") as tmp, ExitStack() as stack:
        env = dict(HOME=tmp, PATH=os.environ.get("PATH", os.defpath), PYTHONUTF8="1")
        if os.name == "nt":
            env.update(USERPROFILE=tmp, SYSTEMROOT=os.environ["SYSTEMROOT"], TMP=tmp, TEMP=tmp,
                       LOCALAPPDATA=str(Path(tmp) / "AppData/Local"))
        if "--installed" in sys.argv:
            cli = [shutil.which("topicboard")]
            mcp = [shutil.which("topicboard-mcp")]
            require(cli[0] and mcp[0], "Put both installed commands on PATH")
        else:
            env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
            cli = [sys.executable, "-B", "-m", "topicboard"]
            mcp = [*cli, "mcp"]

        def admin(*args):
            data = subprocess.check_output([*cli, *args], cwd=tmp, env=env, timeout=15)
            return json.loads(data)

        # These labels model three clients. No AI app, login or network is used.
        a = connect(stack, mcp, env, "codex")
        require(a("list").get("error") == "NOT_INITIALIZED", "Expected an empty HOME")
        default = "AppData/Local/TopicBoard/data" if os.name == "nt" else ".local/share/topicboard"
        require(not (Path(tmp) / default).exists(), "Unexpected auto-init")
        members = "codex,antigravity,workbuddy"
        admin("init", "--clients", members)
        admin("create", "handoff", "--title", "Release review", "--goal", "Verify the build",
              "--scope", "Demo only", "--mode", "relay", "--owner", "codex", "--members", members)
        b = connect(stack, mcp, env, "antigravity")
        c = connect(stack, mcp, env, "workbuddy", "--no-render")
        for peer in (a, b, c):
            require(peer("read")["version"] == 1, "Peers must see the same board")

        assignment = a("assign", base_version=1, request_id="assign", subject="tests",
                       assignee="antigravity", summary="Check the build", evidence="demo plan")
        require(assignment["version"] == 2, "Assignment failed")
        prompt = a("handoff", to="antigravity")
        require(prompt["version"] == 2 and prompt["assignments"] == ["tests"], "Wrong handoff snapshot")
        require(b("read")["state"]["assignments"] == {"tests": "antigravity"}, "Lost assignment")
        print("v2  Codex records the reviewer. Antigravity reads its assignment.")

        update = dict(base_version=2, request_id="report", subject="tests", kind="verified",
                      summary="Build passes", evidence="sample run 7", next_step="Review the log")
        require(b("checkpoint", **update)["version"] == 3, "Checkpoint failed")
        delta = c("read", since_version=2)
        require([e["client"] for e in delta["events"]] == ["antigravity"], "Expected one event")
        note = c("checkpoint", base_version=3, request_id="note", subject="log", kind="progress",
                 summary="Log reviewed", evidence="run 7", next_step="Confirm acceptance")
        require(note["projection"] == "pending", "Expected a deferred view")
        replay = b("checkpoint", **update)
        require(replay["replayed"] and replay["version"] == 3 and replay["current_version"] == 4,
                "A late retry must not post twice")
        require(a("read", since_version=2)["projection"] == "ready", "Failed to refresh views")
        require(a("read", use_cursor=True)["events"] == [], "Duplicate delta")
        log = Path(tmp) / "TopicBoard/handoff/LOG.md"
        require(log.read_text(encoding="utf-8").count("Log reviewed") == 1, "Missing view")
        print("v4  WorkBuddy receives one update. Retrying v3 leaves the board at v4.")

        barrier = Barrier(2)

        def submit(peer):
            barrier.wait(timeout=10)
            return peer("checkpoint", base_version=4, request_id="race", subject="log",
                        kind="progress", summary="Checked", evidence="run 7", next_step="Close")

        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(submit, (a, b)))
        require(sum(r["ok"] for r in replies) == 1 and
                any(r.get("error") == "VERSION_CONFLICT" for r in replies), "Lost concurrent edit")
        require(len(a("read", since_version=4)["events"]) == 1, "Expected one accepted write")
        print("v5  Two writers submit against v4. One wins, the other gets VERSION_CONFLICT.")
        released = a("assign", base_version=5, request_id="release", subject="tests",
                     assignee="release", summary="Reviewed", evidence="run 7")
        require(released["version"] == 6, "Release failed")
        closed = a("close", base_version=6, request_id="close", summary="Accepted", evidence="run 7")
        require(closed["version"] == 7 and c("read")["topic"]["closed"], "Closure failed")
        print("v7  Codex releases the assignment and closes. WorkBuddy confirms closure.")


if __name__ == "__main__":
    main()
