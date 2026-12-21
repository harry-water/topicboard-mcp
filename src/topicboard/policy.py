"""Transport contract, input validation, and filesystem safety checks.

Note on trust boundary: A `--client` label is a cooperative coordination identity,
not a cryptographic security principal. TopicBoard prevents cross-agent race
conditions, accidental overwrites, and blind-mode spoilers on a single-user machine.
"""
from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict

from topicboard import __version__

BASE = Path(__file__).resolve().parent
DEFAULT_CLIENTS = ("claude", "codex", "cursor", "antigravity")
SHAREABLE = ("public", "shared")
VISIBILITIES = ("public", "shared", "restricted", "private")
MODES = ("relay", "parallel", "blind")
TEMPLATES = ("project", "technical", "writing", "research")
LANGUAGES = ("en", "zh")
PUBLIC = "@"
RESERVED_CLIENTS = frozenset({PUBLIC, "release", "local-admin"})
RELEASE = __version__
ID = r"^[a-z0-9][a-z0-9._-]{0,63}$"
KINDS = (
    "brief",
    "progress",
    "verified",
    "proposal",
    "decision",
    "blocker",
    "conflict",
    "resolution",
)


# Stable codes remain machine-readable. Hints describe recovery without
# echoing user-provided payloads or treating a record as permission to act.
HINTS = {
    "NOT_FOUND": "Check the server and client name. Use topic_list to find accessible topics.",
    "NOT_A_MEMBER": "Use topic_read to check topic.members and choose a client in this topic.",
    "BAD_FIELDS": "Use the required fields and omit unsupported arguments.",
    "OWNER_ONLY": "Ask the topic owner to review this action.",
    "CLOSED": "This topic is closed. Read its final state before starting new work.",
    "AMBIGUOUS_CURSOR": "Use since_version or use_cursor, never both.",
    "INVALID_CURSOR": "Check the board and branch. Read current state before resuming.",
    "VERSION_CONFLICT": "Read missing updates and current state. Reassess before writing with a fresh request_id.",
    "REQUEST_REUSED": "Replay the original payload exactly or use a fresh request_id for a different write.",
    "ALREADY_ASSIGNED": "Read state.assignments. Only the owner can release an assignment.",
    "NOT_ASSIGNED": "Read state.assignments and check the subject.",
    "BLIND_LOCKED": "This operation is unavailable during independent review.",
    "OPEN_ISSUES": "Read state.blockers and state.conflicts. The owner must resolve outstanding issues before closure.",
    "ACTIVE_ASSIGNMENTS": (
        "Read state.assignments. After acceptance, the owner can call topic_assign with the same subject "
        "and assignee='release' for each completed assignment. Re-read the version before each write and closure."
    ),
    "INVALID_CLIENT": "Choose a valid lowercase client label. The names release and local-admin are reserved.",
}


class Problem(Exception):
    def __init__(self, code: str, **fields: Any) -> None:
        super().__init__(code)
        if code in HINTS:
            fields.setdefault("hint", HINTS[code])
        self.body: Dict[str, Any] = {"ok": False, "error": code, **fields}


def check(condition: Any, code: str, **fields: Any) -> None:
    if not condition:
        raise Problem(code, **fields)


def check_client_name(name: str) -> None:
    check(
        isinstance(name, str)
        and bool(re.fullmatch(ID, name))
        and ".." not in name
        and name not in RESERVED_CLIENTS,
        "INVALID_CLIENT",
        client=name,
    )


def ident(hint: str) -> Dict[str, Any]:
    return {"type": "string", "pattern": ID, "maxLength": 64, "description": hint}


def line(n: int, hint: str) -> Dict[str, Any]:
    return {"type": "string", "minLength": 1, "maxLength": n, "description": hint}


def num(minimum: int = 0, maximum: int = 2147483647) -> Dict[str, Any]:
    return {"type": "integer", "minimum": minimum, "maximum": maximum}


def spec(name: str, desc: str, properties: Dict[str, Any], required: list) -> Dict[str, Any]:
    return {
        "name": "topic_" + name,
        "description": desc,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    }


_KEY = {
    "topic_id": ident("Topic identifier"),
    "session_id": ident("Stable anonymous short ID for this session; distinct per session"),
}
_COMMON = {
    **_KEY,
    "base_version": num(1),
    "request_id": ident("Unique ID for this mutation; reuse exact ID and payload on retry"),
    "summary": line(240, "Concise outcome or intent; do not paste secrets or raw transcripts"),
    "evidence": line(220, "Verifiable basis such as test output, commit hash, version, or receipt"),
}
_EXTRA = {
    "next_step": line(160, "Next action or unblock condition"),
    "reference": line(160, "Approved source artifact ID, version, or section"),
}
_SUBJECT = ident("Stable key shared by events referring to the same fact, blocker, or task")

TOOLS = [
    spec(
        "list",
        "List active topics visible to this client. Read-only overview; does not claim or assign tasks.",
        {"include_closed": {"type": "boolean"}},
        [],
    ),
    spec(
        "read",
        "Read current state including active assignments. Delta pages omit state. Resume from the last confirmed since_version via next_since_version until has_more is false.",
        {**_KEY, "since_version": num(), "use_cursor": {"type": "boolean"}, "limit": num(1, 20)},
        list(_KEY),
    ),
    spec(
        "handoff",
        "Make a read-only prompt for a fellow member on an open topic. No dispatch or authorization.",
        {"topic_id": _KEY["topic_id"], "to": ident("Target client already in this topic")},
        ["topic_id", "to"],
    ),
    spec(
        "checkpoint",
        "Record an evidence-backed checkpoint. Reuse subject for the same fact. Use a consistent summary per result. A changed result can reopen a resolution. Only the owner may post decision, resolution, or pre-answer blind brief. Read latest version first.",
        {
            **_COMMON,
            "subject": _SUBJECT,
            "kind": {"type": "string", "enum": list(KINDS)},
            **_EXTRA,
        },
        [*_COMMON, "subject", "kind", "next_step"],
    ),
    spec(
        "assign",
        "Owner-only: record or release a task assignment (pass assignee='release' to clear). Does not dispatch or invoke other agents.",
        {
            **_COMMON,
            "subject": _SUBJECT,
            "assignee": ident("Member client name to assign, or 'release' to clear"),
            **_EXTRA,
        },
        [*_COMMON, "subject", "assignee"],
    ),
    spec(
        "close",
        "Owner-only: close a topic once all blockers, conflicts, and assignments are resolved, generating a REVIEW.md draft.",
        {**_COMMON, **_EXTRA},
        list(_COMMON),
    ),
]

SCHEMAS = {t["name"]: t["inputSchema"] for t in TOOLS}


def validate(tool: str, args: Any) -> None:
    check(tool in SCHEMAS, "UNKNOWN_TOOL")
    schema = SCHEMAS[tool]
    check(
        type(args) is dict and set(schema["required"]) <= args.keys() <= schema["properties"].keys(),
        "BAD_FIELDS",
        required=schema["required"],
    )
    for key, value in args.items():
        prop = schema["properties"][key]
        expected_type = {"integer": int, "string": str, "boolean": bool}[prop["type"]]
        valid = type(value) is expected_type
        if valid and type(value) is int:
            valid = prop["minimum"] <= value <= prop["maximum"]
        if valid and type(value) is str:
            valid = (
                0 < len(value) <= prop.get("maxLength", 64)
                and value == value.strip()
                and not any(unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zl", "Zp") for ch in value)
                and ("enum" not in prop or value in prop["enum"])
                and ("pattern" not in prop or (bool(re.fullmatch(prop["pattern"], value)) and ".." not in value))
            )
        if not valid:
            if "enum" in prop:
                hint = f"Choose one of the listed values for {key}."
                if key == "kind":
                    hint = ("Choose a listed kind. Use verified for an evidence-backed review, "
                            "proposal for a suggestion, or progress for work in progress. "
                            "Owner and mode restrictions still apply.")
                raise Problem("BAD_VALUE", field=key, allowed=prop["enum"], hint=hint)
            if "pattern" in prop:
                hint = "Use 1-64 lowercase ASCII letters, digits, dots, underscores or hyphens. Start with a letter or digit and avoid '..'."
            elif expected_type is str:
                hint = f"Use 1-{prop.get('maxLength', 64)} characters on one line without surrounding spaces or control characters."
            elif expected_type is int:
                hint = f"Use an integer from {prop['minimum']} to {prop['maximum']}."
            else:
                hint = "Use a boolean (true or false)."
            raise Problem("BAD_VALUE", field=key, hint=hint)
    check(not (args.get("use_cursor") and "since_version" in args), "AMBIGUOUS_CURSOR")


def is_private_stat(st: os.stat_result) -> bool:
    """Verify POSIX owner UID and private (0700/0600) mode bits where supported."""
    if not hasattr(os, "getuid"):
        return True
    return st.st_uid == os.getuid() and (st.st_mode & 0o077) == 0


def private_dir(path: Path, create: bool = True) -> Path:
    """Ensure a directory is real (not a symlink), owned by current user, and mode 0700 on POSIX."""
    check(path.is_absolute(), "UNSAFE_DIRECTORY", path=str(path), hint="Path must be absolute.")
    check(not path.is_symlink(), "UNSAFE_DIRECTORY", path=str(path), hint="Directory must not be a symlink.")
    check(not path.exists() or path.is_dir(), "UNSAFE_DIRECTORY", path=str(path), hint="Path exists and is not a directory.")
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    check(
        path.exists() and not path.is_symlink(),
        "UNSAFE_DIRECTORY",
        path=str(path),
        hint="Directory does not exist or is a symlink.",
    )
    st = path.stat()
    check(
        path.is_dir() and is_private_stat(st),
        "UNSAFE_DIRECTORY",
        path=str(path),
        hint=f"Directory must be owned by you with mode 0700 (try: chmod 700 {path}).",
    )
    return path
