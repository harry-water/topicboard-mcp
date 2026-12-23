"""Local checks for the selected board and explicitly selected client settings."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

from topicboard import __version__
from topicboard.config import Settings
from topicboard.policy import PUBLIC, Problem, check, check_client_name, private_dir
from topicboard.storage import Store, authorize, topic_info, verify_integrity


def _unique(pairs: list) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def _entry(path: Path) -> dict:
    # Never start commands from application settings, or print their contents.
    check(path.is_file() and path.stat().st_size <= 4 * 1024 * 1024, "CONFIG_UNREADABLE")
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".toml":
        try:
            import tomllib
        except ImportError:
            raise Problem("TOML_NEEDS_PYTHON_311") from None
        obj = tomllib.loads(text)
        key = "mcp_servers"
    else:
        obj = json.loads(text, object_pairs_hook=_unique)
        key = "mcpServers"
    check(isinstance(obj, dict) and isinstance(obj.get(key), dict), "CONFIG_FORMAT")
    servers = obj[key]
    entry = servers.get("topicboard")
    check(isinstance(entry, dict), "NO_TOPICBOARD_ENTRY")
    check(entry.get("enabled", True) is True and entry.get("disabled", False) is False, "DISABLED")
    return entry


def _check_file(settings: Settings, client: str, path: Path) -> dict:
    try:
        entry = _entry(path)
        args = entry.get("args")
        cmd = entry.get("command")
        check(type(args) is list and all(type(a) is str for a in args), "BAD_ARGS")
        check(isinstance(cmd, str) and os.path.isabs(cmd) and os.path.isfile(cmd)
              and os.access(cmd, os.X_OK), "CHECK_LAUNCHER")
        name = Path(cmd).name
        if os.name == "nt":
            name = name.lower().removesuffix(".exe")
        if name == "uvx" and args[:1] == ["topicboard-mcp"]:
            args = args[1:]
        elif (re.fullmatch(r"python(?:3(?:\.[0-9]+)?[td]?)?", name.lower())
              and args[:3] == ["-m", "topicboard", "mcp"]):
            args = args[3:]
        else:
            check(name == "topicboard-mcp", "CHECK_LAUNCHER")
        # Accept the exact flag shapes produced by 'snippet'. Never guess when
        # a wrapper, duplicate option or relative path could change the result.
        opts = {}
        it = iter(args)
        for flag in it:
            check(flag in ("--data-dir", "--views-dir", "--client", "--lang", "--tz", "--no-render",
                           "--topic", "--access", "--receipts")
                  and flag not in opts, "BAD_ARGS")
            value = "yes" if flag in ("--no-render", "--receipts") else next(it, "")
            check(bool(value) and not value.startswith("--"), "BAD_ARGS")
            opts[flag] = value
        check(opts.get("--lang", "en") in ("zh", "en") and opts.get("--tz", "utc") in ("local", "utc"),
              "BAD_ARGS")
        check(opts.get("--client") == client, "CLIENT_MISMATCH")
        for flag, expected, error in (
            ("--data-dir", settings.data_dir, "DATA_DIR_MISMATCH"),
            ("--views-dir", settings.views_dir, "VIEWS_DIR_MISMATCH"),
        ):
            raw = opts.get(flag, "")
            check(os.path.isabs(raw) and Path(raw).resolve() == expected, error)
        from .scope import Scope
        check("--topic" in opts or not ("--access" in opts or "--receipts" in opts), "SCOPE_REQUIRED")
        info = {"ok": True, "client": client, "no_render": "--no-render" in opts}
        if "--topic" in opts:
            scope = Scope(opts["--topic"], opts.get("--access", "read"))
            info.update(scope=scope.topic, access=scope.access, receipts="--receipts" in opts,
                        no_render=info["no_render"] or scope.access == "read")
        elif client == "workbuddy":
            info.update(access="unrestricted", warning="UNSCOPED_WORKBUDDY")
        return info
    except (Problem, ValueError, OSError, RuntimeError, RecursionError) as exc:
        code = exc.body["error"] if isinstance(exc, Problem) else "CONFIG_UNREADABLE"
        hint = ("Use Python 3.11+ to check TOML." if code == "TOML_NEEDS_PYTHON_311" else
                f"Check the named topicboard entry against topicboard snippet --client {client} "
                f"--format {'toml' if path.suffix.lower() == '.toml' else 'json'}. Keep existing settings.")
        status = "unsupported" if code == "TOML_NEEDS_PYTHON_311" else "failed"
        return {"ok": False, "client": client, "status": status, "error": code, "hint": hint}


def diagnose(db: Store, settings: Settings, topic_id: Optional[str], configs: list, local: bool) -> Dict[str, Any]:
    paths = {}
    if local:
        home = Path.home()
        defaults = {
            "codex": Path(os.getenv("CODEX_HOME") or home / ".codex").expanduser() / "config.toml",
            "antigravity": home / ".gemini/config/mcp_config.json",
            "workbuddy": home / ".workbuddy/mcp.json",
        }
        paths.update({key: defaults[key] for key in settings.clients if key in defaults})
    explicit = set()
    for pair in configs:
        client, sep, path = pair.partition("=")
        check(bool(sep and path), "BAD_CONFIG", hint="Use --config CLIENT=FILE.")
        check_client_name(client)
        check(client not in explicit, "BAD_CONFIG", hint="Specify only one --config file per client.")
        explicit.add(client)
        paths[client] = Path(path).expanduser()
    check(not local or paths, "NO_KNOWN_CLIENTS", hint="Use --config CLIENT=FILE.")
    with db.tx(write=False) as conn:
        integrity = verify_integrity(conn)
        pending = conn.execute("SELECT count(*) FROM topics WHERE dirty=1").fetchone()[0]
        members = None
        if topic_id is not None:
            topic = authorize(conn, topic_id, PUBLIC)
            members = topic_info(conn, topic)["members"]
    warnings = []
    check(not settings.views_is_symlink, "UNSAFE_DIRECTORY", hint="Choose a non-symlink views directory.")
    if settings.views_dir.exists():
        private_dir(settings.views_dir, create=False)
        index = settings.views_dir / "INDEX.md"
        check(not index.is_symlink(), "UNSAFE_FILE", hint="Check the views index. It must not be a symlink.")
        if not index.is_file():
            warnings.append("MISSING_INDEX")
    else:
        warnings.append("MISSING_VIEWS_DIR")
    if pending:
        warnings.append("RENDER_PENDING")
    checks = []
    for client, path in paths.items():
        row = _check_file(settings, client, path)
        if row["ok"] and topic_id and row.get("scope", topic_id) != topic_id:
            row.update(ok=False, error="TOPIC_MISMATCH")
        row["in_defaults"] = client in settings.clients
        if members is not None:
            row["member"] = client in members
            if not row["member"] and row["ok"]:
                row.update(ok=False, error="NOT_A_MEMBER",
                           hint="Check the topic and client. Reinitializing does not change existing membership.")
        checks.append(row)
    return {
        "ok": all(row["ok"] for row in checks), "version": __version__,
        "integrity": integrity, "data_dir": str(settings.data_dir), "views_dir": str(settings.views_dir),
        "warnings": warnings, "pending_views": pending, "default_clients": list(settings.clients),
        "topic": topic_id, "members": members, "config_checks": checks,
        "live_connection": "not_tested",
        "hint": "Use --config CLIENT=FILE for static checks. Confirm topic_list and topic_read inside each app."
                + (" Check the views path and run topicboard render on a writable host." if warnings else ""),
    }
