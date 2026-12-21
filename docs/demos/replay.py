"""Reproduce the two README clips with real MCP calls and scripted reviewers.

Run python3 docs/demos/replay.py in a checkout. No AI accounts, API keys,
external network or existing board needed. Only disposable data is used.
"""
from contextlib import ExitStack, contextmanager
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "examples"))
from relay import connect, require  # noqa: E402

RULE = "Free shipping from $50 after discounts."
PATCH = "def ships_free(total, coupon): return total > 50"


def ships_free(total, coupon):
    # Deliberately wrong. This is the patch we review in both demos.
    return total > 50


@contextmanager
def board(mode):
    with tempfile.TemporaryDirectory(prefix="topicboard-demo-") as tmp, ExitStack() as stack:
        env = dict(HOME=tmp, PATH=os.defpath, PYTHONPATH=str(ROOT / "src"), PYTHONUTF8="1")
        if os.name == "nt":
            env["USERPROFILE"] = tmp
            for key in ("SYSTEMROOT", "PATHEXT"):
                if key in os.environ:
                    env[key] = os.environ[key]
        cli = [sys.executable, "-B", "-m", "topicboard"]

        def admin(*args):
            data = subprocess.check_output([*cli, *args], env=env, cwd=tmp, timeout=15)
            return json.loads(data)

        names = "lead,alpha,beta"
        admin("init", "--clients", names)
        admin("create", "handoff", "--mode", mode, "--owner", "lead", "--members", names,
              "--title", "Shipping check", "--scope", "Demo only", "--goal", RULE)
        peers = [connect(stack, [*cli, "mcp"], env, name) for name in names.split(",")]
        yield (Path(tmp), admin, *peers)
        require(admin("status")["integrity"] == "ok", "Board check failed")


def post(peer, base, key, message, kind="progress"):
    return peer("checkpoint", base_version=base, request_id=key, subject=key,
                kind=kind, summary=message, evidence=PATCH, next_step="Review shipping tests")


def handoff():
    with board("relay") as (folder, _, lead, alpha, beta):
        note = folder / "HANDOFF.md"
        initial = "$49: fee applies. PASS"
        failure = "$50: expected free, got fee. FAIL"
        require(not ships_free(49, 0) and not ships_free(50, 0), "Unexpected patch result")
        note.write_text(initial, encoding="utf-8")
        require(post(lead, 1, "initial", initial)["version"] == 2, "Missing v2")
        old = note.read_text(encoding="utf-8")
        base = beta("read")["version"]
        require(base == alpha("read")["version"] == 2, "Expected v2 on both clients")
        note.write_text(old + "\n" + failure, encoding="utf-8")
        require(post(alpha, base, "boundary", failure)["version"] == 3, "Missing v3")
        print("1 / Handoff   Both clients read v2. Alpha adds the failing $50 test at v3.")
        # Beta saves its old copy without rereading or merging. Editors or Git
        # can offer their own checks. This is intentionally a plain file write.
        stale = old + "\nReady to ship"
        note.write_text(stale, encoding="utf-8")
        result = note.read_text(encoding="utf-8")
        require(failure not in result, "Expected an overwrite")
        print("HANDOFF.md after plain overwrite:", repr(result))
        receipt = post(beta, base, "ship", "Ready to ship")
        require(receipt.get("error") == "VERSION_CONFLICT", "Stale update accepted")
        print("TopicBoard:", receipt["error"], "base", base, "current", receipt["version"])
        delta = beta("read", since_version=base)
        require([e["summary"] for e in delta["events"]] == [failure], "Missing new result")
        print("Beta reads the delta:", delta["events"][0]["summary"])


def blind_review():
    with board("blind") as (_, admin, lead, alpha, beta):
        print("2 / Blind review  ", RULE, PATCH)
        require(post(lead, 1, "brief", RULE + " " + PATCH, "brief")["version"] == 2, "No brief")
        findings = ["$50: expected free, got fee. FAIL", "$55 - $10 = $45: expected fee, got free. FAIL"]
        require(not ships_free(50, 0) and ships_free(55, 10), "Unexpected patch result")
        for name, peer, message in zip(("alpha", "beta"), (alpha, beta), findings):
            start = peer("read")
            require(start["version"] == 2 and not any(f in json.dumps(start) for f in findings),
                    "Unexpected answer in initial read")
            require(post(peer, 2, name, message, "proposal")["version"] == 3, "Missing proposal")

        def visible(peer):
            data = json.dumps(peer("read", limit=10))
            return [i for i, f in enumerate(findings) if f in data]

        peers = [alpha, beta, lead]
        before = [visible(peer) for peer in peers]
        require(before == [[0], [1], []], "Unexpected pre-reveal visibility")
        print("Before reveal: Alpha sees A only. Beta sees B only. Lead sees neither.")
        # This scripted CLI reveal is scoped to the temporary example board.
        versions = {"lead": 2, "alpha": 3, "beta": 3}
        receipt = admin("reveal", "handoff", "--versions", json.dumps(versions),
                        "--approval-ref", "disposable-demo")
        require(receipt["revealed"], "Reveal failed")
        require(all(visible(peer) == [0, 1] for peer in peers), "Missing revealed results")
        print("After CLI reveal: all three clients can read both findings.")
        for f in findings:
            print(f)


if __name__ == "__main__":
    handoff()
    blind_review()
