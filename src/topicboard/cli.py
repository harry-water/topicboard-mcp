"""Human admin CLI for TopicBoard.

Topic creation, blind-mode reveal, backup, and integrity checks live here
and are never exposed through the MCP tool surface.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import sqlite3
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from topicboard import __version__
from topicboard.config import default_views_dir, load_settings, parse_clients, write_config
from topicboard.policy import (
    LANGUAGES,
    MODES,
    PUBLIC,
    TEMPLATES,
    TOOLS,
    VISIBILITIES,
    Problem,
    check,
    check_client_name,
)
from topicboard.scope import Scope, add_scope_args
from topicboard.storage import (
    Store, authorize, compute_state, fetch_events, handoff, is_blind, topic_info, verify_integrity,
)

# Client names are stable board identities, independent of the app display name.
WINDOWS_APPS = {
    "qwenwork": {"name": "千问办公", "format": "json", "tested": "2.8.0"},
    "doubao": {"name": "豆包工作", "format": "fields", "tested": "2.42.5"},
    "workbuddy": {"name": "WorkBuddy", "format": "json", "tested": "5.13.2",
                  "requires_topic": True, "default_access": "read"},
}


def _emit(payload: Dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _add_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--data-dir", help="Path to SQLite data directory (default: ~/.local/share/topicboard)")
    parser.add_argument("--views-dir", help="Path to read-only Markdown views directory (default: ~/TopicBoard)")
    parser.add_argument("--lang", choices=list(LANGUAGES), help="Markdown view language (en or zh)")
    parser.add_argument("--tz", choices=["local", "utc"], help="Timestamp timezone mode (local or utc)")


def cmd_init(args: argparse.Namespace) -> int:
    raw_views = args.views_dir or os.environ.get("TOPICBOARD_VIEWS_DIR") or str(default_views_dir())
    raw_views_path = Path(raw_views).expanduser()
    check(
        not raw_views_path.is_symlink(),
        "UNSAFE_DIRECTORY",
        path=str(raw_views_path),
        hint="Views directory must not be a symlink.",
    )
    settings = load_settings(
        data_dir=args.data_dir,
        views_dir=args.views_dir,
        clients=args.clients,
        lang=args.lang,
        tz=args.tz,
    )
    if not (settings.data_dir / "topics.sqlite3").exists() and settings.views_dir.exists():
        # Allow initializing into an empty pre-created 0700 directory, reject non-empty foreign dirs
        check(not any(settings.views_dir.iterdir()), "VIEWS_OCCUPIED", path=str(settings.views_dir))

    db = Store(
        settings.data_dir,
        settings.views_dir,
        initialize=True,
        lang=settings.lang,
        tz=settings.tz,
    )
    try:
        cfg_path = write_config(settings)
        if args.with_example:
            exists = db.c.execute(
                "SELECT 1 FROM topics WHERE topic_id='welcome-topic'"
            ).fetchone()
            if not exists:
                owner = settings.clients[0]
                db.create(
                    topic_id="welcome-topic",
                    title="Welcome to TopicBoard",
                    goal="Verify multi-client reading, delta paging, and optimistic-lock checkpoints.",
                    scope="Sandbox walkthrough topic only. No external side effects authorized.",
                    template="project",
                    mode="parallel",
                    visibility="shared",
                    owner=owner,
                    summary="Initialized example topic for first-run verification.",
                    evidence="topicboard init --with-example",
                    next_step="Connect two MCP clients and call topic_list followed by topic_read.",
                    members=settings.clients,
                )
        proj = db.flush(force=True)
        _emit(
            {
                "ok": proj == "ready",
                "version": __version__,
                "initialized": True,
                "data_dir": str(settings.data_dir),
                "views_dir": str(settings.views_dir),
                "config": str(cfg_path),
                "clients": list(settings.clients),
                "lang": settings.lang,
                "tz": settings.tz,
                "projection": proj,
            }
        )
        return 0 if proj == "ready" else 2
    finally:
        db.close()


def _committed(projection: str, **fields: Any) -> int:
    # A view failure cannot undo a successful transaction.
    result = {"ok": True, "committed": True, "projection": projection, **fields}
    if projection == "pending":
        result["hint"] = (
            "Committed. Do not repeat this action. Fix the views directory and "
            "run 'topicboard render' on the same board."
        )
    _emit(result)
    return 0


def cmd_create(args: argparse.Namespace) -> int:
    settings = load_settings(
        data_dir=args.data_dir,
        views_dir=args.views_dir,
        lang=args.lang,
        tz=args.tz,
    )
    members = parse_clients(args.members) if args.members else settings.clients
    owner = args.owner or members[0]
    summary = args.summary or f"Topic created ({args.mode} mode)."
    evidence = args.evidence or "Created via local topicboard CLI"
    next_step = args.next_step or "Read current state and record the first checkpoint."

    db = Store(settings.data_dir, settings.views_dir, lang=settings.lang, tz=settings.tz)
    try:
        db.create(
            topic_id=args.topic_id,
            title=args.title,
            goal=args.goal,
            scope=args.scope,
            template=args.template,
            mode=args.mode,
            visibility=args.visibility,
            owner=owner,
            summary=summary,
            evidence=evidence,
            next_step=next_step,
            members=members,
        )
        proj = db.flush()
        return _committed(
            proj, topic_id=args.topic_id, version=1, owner=owner, members=list(members),
            mode=args.mode, visibility=args.visibility,
        )
    finally:
        db.close()


def cmd_list(args: argparse.Namespace) -> int:
    settings = load_settings(data_dir=args.data_dir, views_dir=args.views_dir, lang=args.lang, tz=args.tz)
    db = Store(settings.data_dir, settings.views_dir, lang=settings.lang, tz=settings.tz)
    try:
        rows = db.c.execute(
            """SELECT topic_id, title, mode, visibility, owner, version, revealed, closed, dirty
               FROM topics WHERE (? OR NOT closed) ORDER BY closed, topic_id""",
            (args.include_closed,),
        ).fetchall()
        _emit({"ok": True, "topics": [dict(r) for r in rows]})
        return 0
    finally:
        db.close()


def cmd_show(args: argparse.Namespace) -> int:
    settings = load_settings(data_dir=args.data_dir, views_dir=args.views_dir, lang=args.lang, tz=args.tz)
    db = Store(settings.data_dir, settings.views_dir, lang=settings.lang, tz=settings.tz)
    try:
        topic = db.c.execute("SELECT * FROM topics WHERE topic_id=?", (args.topic_id,)).fetchone()
        check(topic is not None, "NOT_FOUND")
        branches = {
            row[0]: int(row[1])
            for row in db.c.execute(
                "SELECT branch, version FROM branches WHERE topic_id=? ORDER BY branch",
                (args.topic_id,),
            ).fetchall()
        }
        assignments = dict(
            db.c.execute(
                "SELECT subject, assignee FROM assignments WHERE topic_id=? ORDER BY subject",
                (args.topic_id,),
            ).fetchall()
        )
        _emit(
            {
                "ok": True,
                "topic": dict(topic),
                "branches": branches,
                "assignments": assignments,
            }
        )
        return 0
    finally:
        db.close()


def cmd_status(args: argparse.Namespace) -> int:
    settings = load_settings(data_dir=args.data_dir, views_dir=args.views_dir, lang=args.lang, tz=args.tz)
    db = Store(settings.data_dir, settings.views_dir, lang=settings.lang, tz=settings.tz)
    try:
        integrity = verify_integrity(db.c)
        topics = [
            dict(row)
            for row in db.c.execute(
                """SELECT topic_id, version, mode, visibility, owner, closed, revealed, dirty
                   FROM topics ORDER BY closed, topic_id"""
            ).fetchall()
        ]
        _emit(
            {
                "ok": True,
                "integrity": integrity,
                "data_dir": str(settings.data_dir),
                "views_dir": str(settings.views_dir),
                "topics": topics,
            }
        )
        return 0
    finally:
        db.close()


def cmd_render(args: argparse.Namespace) -> int:
    settings = load_settings(data_dir=args.data_dir, views_dir=args.views_dir, lang=args.lang, tz=args.tz)
    db = Store(settings.data_dir, settings.views_dir, lang=settings.lang, tz=settings.tz)
    try:
        proj = db.flush(force=True)
        _emit({"ok": proj == "ready", "projection": proj, "views_dir": str(settings.views_dir)})
        return 0 if proj == "ready" else 2
    finally:
        db.close()


def cmd_backup(args: argparse.Namespace) -> int:
    settings = load_settings(data_dir=args.data_dir, views_dir=args.views_dir, lang=args.lang, tz=args.tz)
    db = Store(settings.data_dir, settings.views_dir, lang=settings.lang, tz=settings.tz)
    try:
        snap = db.backup()
        _emit({"ok": True, "backup": str(snap)})
        return 0
    finally:
        db.close()


def cmd_reveal(args: argparse.Namespace) -> int:
    settings = load_settings(data_dir=args.data_dir, views_dir=args.views_dir, lang=args.lang, tz=args.tz)
    check(args.approval_ref, "APPROVAL_REQUIRED")
    check(bool(args.versions) ^ bool(args.confirm_current), "VERSIONS_REQUIRED")
    db = Store(settings.data_dir, settings.views_dir, lang=settings.lang, tz=settings.tz)
    try:
        if args.confirm_current:
            expected = db.branch_versions(args.topic_id)
        else:
            try:
                expected = json.loads(args.versions)
            except ValueError:
                raise Problem("BAD_VERSIONS")
            check(
                isinstance(expected, dict)
                and all(isinstance(k, str) and type(v) is int and v > 0 for k, v in expected.items()),
                "BAD_VERSIONS",
            )
        db.check_reveal_ready(args.topic_id, expected)
        snap = db.backup()
        proj = db.reveal(args.topic_id, expected, args.approval_ref)
        return _committed(
            proj, topic_id=args.topic_id, revealed=True, revealed_versions=expected,
            backup=str(snap),
        )
    finally:
        db.close()


def cmd_contract(_args: argparse.Namespace) -> int:
    _emit({"version": __version__, "tools": TOOLS})
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from topicboard.server import run_mcp_args

    run_mcp_args(args)
    return 0


def cmd_clients(args: argparse.Namespace) -> int:
    _emit({"windows": WINDOWS_APPS, "transport": "stdio", "local": True})
    return 0


def cmd_snippet(args: argparse.Namespace) -> int:
    if args.app:
        args.client = args.app
        args.format = args.format or WINDOWS_APPS[args.app]["format"]
    check_client_name(args.client)
    launcher_name = "topicboard-mcp.exe" if os.name == "nt" else "topicboard-mcp"
    sibling = Path(sys.argv[0]).resolve().parent / launcher_name
    exe = str(sibling) if sibling.is_file() and os.access(sibling, os.X_OK) else shutil.which("topicboard-mcp")
    env: Dict[str, str] = {}
    if args.uvx:
        launcher = shutil.which("uvx")
        check(launcher is not None, "UVX_NOT_FOUND", hint="Install uv or omit --uvx.")
        cmd = str(Path(launcher).absolute())
        mcp_args = ["topicboard-mcp", "--client", args.client]
    elif exe:
        cmd = str(Path(exe).resolve())
        mcp_args: List[str] = ["--client", args.client]
    else:
        cmd = str(Path(sys.executable).resolve())
        mcp_args = ["-m", "topicboard", "mcp", "--client", args.client]
        src_root = str(Path(__file__).resolve().parents[1])
        env["PYTHONPATH"] = src_root
    scope = Scope.from_args(args)
    if scope:
        mcp_args += ["--topic", scope.topic, "--access", scope.access]
        if args.receipts:
            mcp_args.append("--receipts")
    if args.no_render:
        mcp_args.append("--no-render")
    # Desktop clients often inherit a different environment from the shell.
    settings = load_settings(
        data_dir=args.data_dir, views_dir=args.views_dir, lang=args.lang, tz=args.tz
    )
    mcp_args += ["--data-dir", str(settings.data_dir), "--views-dir", str(settings.views_dir)]
    if args.lang:
        mcp_args += ["--lang", settings.lang]
    if args.tz:
        mcp_args += ["--tz", settings.tz]

    if args.format == "fields":
        # The UI takes individual arguments. A shell command would lose spaces.
        values = ["topicboard", "STDIO", cmd, *mcp_args, *env.values()]
        check(all(not any(c in value for c in "\r\n") for value in values), "BAD_CONFIG")
        print("name = topicboard\ntransport = STDIO")
        print(f"command = {cmd}")
        for index, value in enumerate(mcp_args, 1):
            print(f"arg[{index}] = {value}")
        for key, value in env.items():
            print(f"env[{key}] = {value}")
    elif args.format == "toml":
        lines = ["[mcp_servers.topicboard]", f"command = {json.dumps(cmd)}", f"args = {json.dumps(mcp_args)}"]
        if env:
            lines.append("[mcp_servers.topicboard.env]")
            for k, v in env.items():
                lines.append(f"{k} = {json.dumps(v)}")
        print("\n".join(lines))
    elif args.format == "claude":
        parts = ["claude", "mcp", "add", "topicboard"]
        for k, v in env.items():
            parts += ["-e", f"{k}={v}"]
        parts += ["--", cmd, *mcp_args]
        if os.name == "nt":
            print("claude mcp add topicboard " + " ".join(
                "'" + p.replace("'", "''") + "'" for p in parts[4:]))
        else:
            print(" ".join(shlex.quote(p) for p in parts))
    else:
        entry: Dict[str, Any] = {"command": cmd, "args": mcp_args}
        if env:
            entry["env"] = env
        print(json.dumps({"mcpServers": {"topicboard": entry}}, ensure_ascii=False, indent=2))
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    """Read one board snapshot without updating sessions or Markdown projections."""
    from topicboard.doctor import diagnose
    from topicboard.renderer import render_log_doc, render_state_doc

    settings = load_settings(
        data_dir=args.data_dir, views_dir=args.views_dir, lang=args.lang, tz=args.tz
    )
    db = Store(settings.data_dir, settings.views_dir, lang=settings.lang, tz=settings.tz)
    try:
        if args.command == "wake":
            from topicboard.wake import wake
            print(json.dumps(wake(db, args)), flush=True)
            return 0
        if args.command == "wait":
            from topicboard.events import receive
            print(json.dumps(receive(db, args)), flush=True)
            return 0
        if args.command == "doctor":
            report = diagnose(db, settings, args.topic_id, args.config, args.local)
            _emit(report)
            return 0 if report["ok"] else 2
        with db.tx(write=False) as conn:
            if args.command == "handoff":
                result = handoff(conn, args.topic_id, args.to, settings.lang)
                if args.json:
                    _emit(result)
                else:
                    print(result["prompt"])
                return 0
            topic = authorize(conn, args.topic_id, PUBLIC)
            check(not is_blind(topic), "BLIND_LOCKED")
            members = topic_info(conn, topic)["members"]
            state = compute_state(conn, topic, PUBLIC)
            history = fetch_events(conn, args.topic_id, PUBLIC)
            text = render_state_doc(topic, state, members, settings.lang, standalone=True)
            text += "\n\n" + render_log_doc(topic, history, settings.lang, standalone=True) + "\n"
    finally:
        db.close()
    if args.output:
        path = Path(args.output)
        if os.name == "nt":
            from .winfiles import local_path
            local_path(path.parent)
            check(":" not in path.name and not path.name.endswith((".", " ")),
                  "UNSAFE_OUTPUT")
        dest = path.parent.resolve(strict=True) / path.name
        # Compare directory identities, including aliases on case-insensitive volumes.
        for managed in (settings.data_dir, settings.views_dir):
            inside = managed.exists() and any(parent.samefile(managed) for parent in dest.parents)
            check(dest != managed and not inside, "UNSAFE_OUTPUT",
                  hint="Choose a new file outside the data and managed views directories.")
        try:
            # Publish only a complete file. A hard link cannot replace an existing name.
            fd, temp_name = tempfile.mkstemp(dir=dest.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    if os.name == "nt":
                        from .winfiles import secure_export
                        secure_export(Path(temp_name))
                    stream.write(text)
                    stream.flush()
                    os.fsync(stream.fileno())
                if os.name == "nt":
                    os.rename(temp_name, dest)  # Exclusive on Windows.
                else:
                    os.link(temp_name, dest)
            finally:
                if os.path.lexists(temp_name):
                    os.unlink(temp_name)
        except FileExistsError:
            raise Problem("OUTPUT_EXISTS", hint="Choose a new file. Exports never replace existing files.") from None
        except OSError as exc:
            raise Problem("EXPORT_FAILED", reason=type(exc).__name__,
                          hint="Check free space, write permission and hard-link support, or omit -o for stdout.") from exc
    else:
        sys.stdout.write(text)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="topicboard",
        description="TopicBoard: zero-dependency local shared topic board (MCP + CLI) for AI coding agents.",
        allow_abbrev=False,
    )
    parser.add_argument("--version", action="version", version=f"topicboard {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize local SQLite authority, config.json, and Markdown views.")
    _add_common_args(p_init)
    profiles = sub.add_parser("clients", help="List tested Windows apps and their native configuration formats.")
    profiles.set_defaults(func=cmd_clients)
    group = p_init.add_mutually_exclusive_group()
    group.add_argument("--windows-apps", dest="clients", action="store_const", const="qwenwork,doubao",
                       help="Set default clients to QwenWork and Doubao Work for a new Windows trial.")
    group.add_argument(
        "--clients",
        help="Comma-separated default client names (default: claude,codex,cursor,antigravity)",
    )
    p_init.add_argument(
        "--with-example",
        action="store_true",
        help="Seed one generic welcome-topic for quick verification.",
    )
    p_init.set_defaults(func=cmd_init)

    p_create = sub.add_parser("create", help="Create a new topic (human admin only).")
    _add_common_args(p_create)
    p_create.add_argument("topic_id", help="Topic slug (lowercase letters, digits, ., _, -)")
    p_create.add_argument("--title", required=True, help="Human-readable topic title")
    p_create.add_argument("--goal", required=True, help="Clear objective of the topic")
    p_create.add_argument("--scope", required=True, help="Authorized scope and explicit boundaries")
    p_create.add_argument("--owner", help="Owner client name (defaults to first member)")
    p_create.add_argument("--members", help="Comma-separated participating clients (defaults to config clients)")
    p_create.add_argument("--mode", choices=list(MODES), default="parallel", help="Collaboration mode")
    p_create.add_argument("--template", choices=list(TEMPLATES), default="project", help="Topic template")
    p_create.add_argument(
        "--visibility",
        choices=list(VISIBILITIES),
        default="shared",
        help="shared/public: visible to MCP & Markdown; restricted/private: local CLI only (hidden/frozen)",
    )
    p_create.add_argument("--summary", help="Initial created event summary")
    p_create.add_argument("--evidence", help="Initial created event evidence/reference")
    p_create.add_argument("--next-step", help="Initial next step")
    p_create.set_defaults(func=cmd_create)

    p_list = sub.add_parser("list", help="List topics in the local database.")
    _add_common_args(p_list)
    p_list.add_argument("--include-closed", action="store_true", help="Include closed topics")
    p_list.set_defaults(func=cmd_list)

    p_show = sub.add_parser("show", help="Show topic metadata, branch versions, and assignments.")
    _add_common_args(p_show)
    p_show.add_argument("topic_id", help="Topic identifier")
    p_show.set_defaults(func=cmd_show)

    p_reveal = sub.add_parser("reveal", help="Reveal a blind-mode topic after taking a verified backup.")
    _add_common_args(p_reveal)
    p_reveal.add_argument("topic_id", help="Blind topic identifier")
    p_reveal.add_argument("--approval-ref", required=True, help="Human approval note or reference")
    p_reveal.add_argument(
        "--versions",
        help='Strict CAS JSON object of expected member branch versions, e.g. \'{"claude":2,"codex":2}\'',
    )
    p_reveal.add_argument(
        "--confirm-current",
        action="store_true",
        help="Reveal against current branch versions without manually typing --versions JSON",
    )
    p_reveal.set_defaults(func=cmd_reveal)

    p_status = sub.add_parser("status", help="Run SQLite integrity checks and list topic states.")
    _add_common_args(p_status)
    p_status.set_defaults(func=cmd_status)

    doctor = sub.add_parser("doctor", help="Check the board and optionally compare local client settings.")
    _add_common_args(doctor)
    doctor.add_argument("--topic", dest="topic_id", help="Also verify membership for a shareable topic.")
    doctor.add_argument("--config", action="append", default=[], metavar="CLIENT=FILE",
                        help="Compare a JSON or TOML client file against this board (repeatable).")
    doctor.add_argument("--local", action="store_true",
                        help="Check known settings paths for configured Codex, Antigravity and WorkBuddy clients.")
    doctor.set_defaults(func=cmd_inspect)

    prompt = sub.add_parser("handoff", help="Print a paste-ready prompt for an existing member. No dispatch.")
    _add_common_args(prompt)
    prompt.add_argument("topic_id")
    prompt.add_argument("--to", required=True, help="Recipient client name")
    prompt.add_argument("--json", action="store_true", help="Include version and assignment keys as JSON.")
    prompt.set_defaults(func=cmd_inspect)

    export = sub.add_parser("export", help="Export a shareable topic and its history to one Markdown document.")
    _add_common_args(export)
    export.add_argument("topic_id")
    export.add_argument("--output", "-o", help="New file only. Default is standard output.")
    export.set_defaults(func=cmd_inspect)

    for verb in ("wait", "wake"):
        label = "Wait for one matching Windows event." if verb == "wait" else "Deliver one verified Windows event with a durable receipt."
        watch = sub.add_parser(verb, help=label, allow_abbrev=False)
        _add_common_args(watch)
        watch.add_argument("topic_id")
        watch.add_argument("--after", required=True, type=int, help="Exact version before the new checkpoint")
        watch.add_argument("--from", dest="source", required=True)
        watch.add_argument("--to", required=True)
        watch.add_argument("--subject", required=True)
        watch.add_argument("--kind", choices=["progress", "verified"], required=True)
        watch.add_argument("--request-id", required=True)
        watch.add_argument("--timeout", type=int, default=120, help="Maximum wait in seconds (1-600)")
        if verb == "wait":
            watch.add_argument("--check", action="store_true", help="Verify the expected head without waiting")
        else:
            how = watch.add_mutually_exclusive_group()
            how.add_argument("--status", action="store_true", help="Inspect the receipt without delivering")
            how.add_argument("--resume", dest="check", action="store_true",
                             help="Deliver an unclaimed event already at the expected head")
            watch.add_argument("--action", choices=("signal", "flash", "draft"), default="signal",
                               help="Signal on stdout, flash an existing window, or request a WorkBuddy draft")
            watch.add_argument("--workspace", help="Trusted local WorkBuddy folder (draft requires --resume)")
            watch.add_argument("--empty-draft", action="store_true", help="I verified the WorkBuddy input is empty")
        watch.set_defaults(func=cmd_inspect)

    p_render = sub.add_parser("render", help="Force re-render all read-only Markdown views.")
    _add_common_args(p_render)
    p_render.set_defaults(func=cmd_render)

    p_backup = sub.add_parser("backup", help="Create a hot verified read-only SQLite backup.")
    _add_common_args(p_backup)
    p_backup.set_defaults(func=cmd_backup)

    p_contract = sub.add_parser("contract", help="Print MCP tool schemas as JSON.")
    p_contract.set_defaults(func=cmd_contract)

    p_mcp = sub.add_parser("mcp", help="Run the stdio MCP server for one client.")
    _add_common_args(p_mcp)
    p_mcp.add_argument("--client", required=True, help="Client identifier")
    p_mcp.add_argument("--no-render", action="store_true", help="Do not write Markdown views from this client")
    add_scope_args(p_mcp)
    p_mcp.set_defaults(func=cmd_mcp)

    p_snippet = sub.add_parser(
        "snippet",
        help="Print ready-to-paste MCP client config using absolute paths (avoids GUI PATH issues).",
    )
    _add_common_args(p_snippet)
    identity = p_snippet.add_mutually_exclusive_group(required=True)
    identity.add_argument("--client", help="Client identifier (e.g. claude, codex, cursor, antigravity)")
    identity.add_argument("--app", choices=tuple(WINDOWS_APPS),
                          help="Use a tested Windows client name and its preferred configuration format.")
    p_snippet.add_argument(
        "--format",
        choices=["json", "toml", "claude", "fields"],
        help="Output format: json (default for --client), fields (one argument per row), toml, or claude",
    )
    p_snippet.add_argument("--no-render", action="store_true", help="Include --no-render for sandboxed clients")
    p_snippet.add_argument(
        "--uvx", action="store_true", help="Use the uvx launcher instead of a cached executable"
    )
    add_scope_args(p_snippet)
    p_snippet.set_defaults(func=cmd_snippet)

    return parser


def main(argv: Optional[List[str]] = None) -> None:
    os.umask(0o077)
    if os.name == "nt":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        try:
            code = args.func(args)
        except (OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
            if args.func != cmd_inspect:
                raise
            raise Problem("INSPECTION_FAILED", reason=type(exc).__name__,
                          hint="Check board configuration, database, paths and permissions.") from exc
        if code:
            sys.exit(code)
    except Problem as exc:
        print(json.dumps(exc.body, ensure_ascii=False), file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
