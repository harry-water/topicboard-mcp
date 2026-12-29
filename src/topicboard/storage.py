"""Single local SQLite authority.

Every mutation checks visibility, idempotency, and optimistic concurrency (CAS)
inside a single IMMEDIATE transaction.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

from topicboard.policy import (
    BASE,
    ID,
    LANGUAGES,
    MODES,
    PUBLIC,
    SHAREABLE,
    TEMPLATES,
    VISIBILITIES,
    Problem,
    check,
    check_client_name,
    private_dir,
    validate,
)


def clock(tz_mode: str = "local") -> str:
    if tz_mode == "utc":
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
    return datetime.now().astimezone().isoformat(timespec="seconds")


def fingerprint(tool: str, args: Dict[str, Any]) -> str:
    payload = json.dumps([tool, args], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def is_blind(topic: sqlite3.Row) -> bool:
    return topic["mode"] == "blind" and not topic["revealed"]


def branch_head(conn: sqlite3.Connection, topic_id: str, branch: str) -> int:
    row = conn.execute(
        "SELECT version FROM branches WHERE topic_id=? AND branch=?",
        (topic_id, branch),
    ).fetchone()
    check(row is not None, "NOT_FOUND")
    return int(row[0])


def authorize(conn: sqlite3.Connection, topic_id: str, branch: str) -> sqlite3.Row:
    topic = conn.execute("SELECT * FROM topics WHERE topic_id=?", (topic_id,)).fetchone()
    check(
        topic is not None
        and topic["visibility"] in SHAREABLE
        and conn.execute(
            "SELECT 1 FROM branches WHERE topic_id=? AND branch=?",
            (topic_id, branch),
        ).fetchone()
        is not None,
        "NOT_FOUND",
    )
    return topic


def require_member(conn: sqlite3.Connection, topic_id: str, target: str) -> None:
    """Only check recipients after verifying caller visibility and topic state."""
    check_client_name(target)
    check(conn.execute("SELECT 1 FROM branches WHERE topic_id=? AND branch=?",
                       (topic_id, target)).fetchone() is not None, "NOT_A_MEMBER")


def handoff(conn: sqlite3.Connection, topic_id: str, target: str, lang: str,
            caller: str = PUBLIC) -> Dict[str, Any]:
    """Build a pointer, never copy prose, move cursors or dispatch work."""
    topic = authorize(conn, topic_id, caller)
    check(not is_blind(topic), "BLIND_LOCKED")
    check(not topic["closed"], "CLOSED")
    require_member(conn, topic_id, target)
    version = branch_head(conn, topic_id, target)
    subjects = [row[0] for row in conn.execute(
        "SELECT subject FROM assignments WHERE topic_id=? AND assignee=? ORDER BY subject",
        (topic_id, target),
    )]
    # Only bounded identifiers from the protocol are interpolated into prompts.
    check(all(re.fullmatch(ID, value) for value in [topic_id, *subjects]), "BAD_VALUE", field="identifier")
    labels = ", ".join(subjects[:5])
    if len(subjects) > 5:
        labels += ", …"
    if lang == "zh":
        prompt = (
            f"请以 {target} 在 TopicBoard 用本会话独立的 session_id 调用 topic_read，读取主题 {topic_id}。"
            f"生成提示时为 v{version}，当时分工为 {labels or '无'}。"
            "如需补读，用自己的上次确认版本作为 since_version，按 next_since_version 翻至 has_more=false。"
            "首次接手且需要完整历史时从 0 补读。再以普通读取核对目标、范围、冲突和 state.assignments。"
            "分工和记录不代表授权。若工作台不符、分工已变或授权不清，先向我确认。"
        )
    else:
        prompt = (
            f"As {target}, use TopicBoard topic_read with your own session_id to check {topic_id}. "
            f"At generation (v{version}) your assignments were {labels or 'none'}. "
            "For deltas use your own last confirmed since_version (0 for full history), "
            "paging via next_since_version until has_more=false. Re-read without a cursor to check "
            "the goal, scope, conflicts and state.assignments. Records grant no authority. "
            "Ask me first if the board differs, assignments changed or authorization is unclear."
        )
    return dict(ok=True, topic_id=topic_id, to=target, version=version, assignments=subjects, prompt=prompt)


def topic_info(conn: sqlite3.Connection, topic: sqlite3.Row) -> Dict[str, Any]:
    members = [
        row[0]
        for row in conn.execute(
            "SELECT branch FROM branches WHERE topic_id=? AND branch<>? ORDER BY branch",
            (topic["topic_id"], PUBLIC),
        ).fetchall()
    ]
    base = {
        key: topic[key]
        for key in (
            "topic_id",
            "title",
            "goal",
            "scope",
            "template",
            "mode",
            "visibility",
            "owner",
            "closed",
            "revealed",
        )
    }
    base["members"] = members
    return base


def fetch_events(
    conn: sqlite3.Connection,
    topic_id: str,
    branch: str,
    after: int = 0,
    limit: Optional[int] = None,
    last: bool = False,
    canonical: bool = False,
) -> List[Dict[str, Any]]:
    order_col = "f.event_id" if canonical else "f.version"
    direction = "DESC" if last else "ASC"
    sql = (
        "SELECT f.version, e.branch, e.client, e.created, e.kind, e.subject, "
        "       e.summary, e.evidence, e.next_step, e.reference, e.assignee "
        "FROM feed f JOIN events e ON e.event_id=f.event_id AND f.topic_id=e.topic_id "
        f"WHERE f.topic_id=? AND f.branch=? AND f.version>? ORDER BY {order_col} {direction} LIMIT ?"
    )
    rows = conn.execute(sql, (topic_id, branch, after, limit if limit is not None else -1))
    return [{k: v for k, v in dict(row).items() if v != ""} for row in rows]


# Only normalize complete duration measurements. Do not infer equivalence
# from arbitrary prose, evidence strings, similar spelling or unit conversions.
_DURATION = re.compile(
    r"(?:(?P<label>[A-Za-z][A-Za-z0-9_.-]*)"
    r"(?: +is +| *[=:] *))?"
    r"(?P<value>[+-]?[0-9]+(?:\.[0-9]+)?) *(?P<unit>ms|毫秒|s|秒)"
)


def claim_key(summary: str) -> tuple:
    match = _DURATION.fullmatch(summary)
    if match is None:
        return ("text", summary)
    unit = match["unit"]
    return ("duration", match["label"], match["value"], {"毫秒": "ms", "秒": "s"}.get(unit, unit))


def compute_state(conn: sqlite3.Connection, topic: sqlite3.Row, branch: str) -> Dict[str, Any]:
    topic_id = topic["topic_id"]
    # facts is a compact display. Never discard a second client's agreement
    # when checking later revisions by the first (or second) client.
    claims: Dict[str, Dict[str, Dict[str, Any]]] = {}
    facts: Dict[str, Any] = {}
    decisions: Dict[str, Any] = {}
    blocks: Dict[str, Any] = {}
    conflicts: Dict[str, List[Dict[str, Any]]] = {}
    refs: Dict[str, str] = {}
    latest = None
    brief = None

    for event in fetch_events(conn, topic_id, branch, canonical=True):
        subject = event["subject"]
        kind = event["kind"]
        if kind == "brief":
            brief = event
        if kind in ("verified", "decision", "resolution", "blocker", "conflict"):
            item = {k: event[k] for k in ("version", "created", "client", "summary", "evidence")}
            if kind == "resolution":
                conflicts.pop(subject, None)
                blocks.pop(subject, None)
                facts.pop(subject, None)
                claims.pop(subject, None)
                decisions[subject] = item
            elif kind == "blocker":
                blocks[subject] = item
            elif kind == "conflict":
                group = conflicts.setdefault(subject, [])
                old = facts.get(subject) or decisions.get(subject)
                if old and not group:
                    group.append(old)
                group.append(item)
            else:
                # A resolution resets earlier claims and becomes the new
                # baseline. Only a resolution clears a pending disagreement.
                current = claims.setdefault(subject, {})
                if kind == "verified":
                    current[item["client"]] = item
                    facts[subject] = item
                else:
                    decisions[subject] = item
                if subject in conflicts:
                    conflicts[subject].append(item)
                else:
                    others = list(current.values())
                    if subject in decisions:
                        others.append(decisions[subject])
                    key = claim_key(item["summary"])
                    different = [v for v in others if claim_key(v["summary"]) != key]
                    if different:
                        conflicts[subject] = [*different, item]
        if "reference" in event:
            refs[subject] = event["reference"]
        latest = event

    for subject in conflicts:
        facts.pop(subject, None)
        decisions.pop(subject, None)

    assignments: Dict[str, str] = {}
    if not is_blind(topic):
        assignments = dict(
            conn.execute(
                "SELECT subject, assignee FROM assignments WHERE topic_id=? ORDER BY subject",
                (topic_id,),
            ).fetchall()
        )

    return {
        "latest": latest,
        "brief": brief,
        "verified": facts,
        "decisions": decisions,
        "blockers": blocks,
        "conflicts": conflicts,
        "assignments": assignments,
        "references": refs,
    }


# Checkpoint kinds whose response carries the `conflict` flag.
_CONFLICT_KINDS = ("verified", "conflict", "decision")


def compact_state(state_obj: Dict[str, Any]) -> Dict[str, Any]:
    """Return a bounded snapshot; full history remains pageable via since_version."""
    out: Dict[str, Any] = {"latest": state_obj["latest"]}
    if state_obj["brief"]:
        out["brief"] = state_obj["brief"]
    omitted: Dict[str, int] = {}
    for name, values in state_obj.items():
        if name in ("latest", "brief"):
            continue
        if name == "assignments":
            # A missing assignment can cause two tools to edit the same file.
            out[name] = dict(values)
            continue
        pairs = list(values.items())
        if name in ("verified", "decisions", "blockers"):
            pairs.sort(key=lambda item: item[1]["version"])
        if len(pairs) > 6:
            omitted[name] = len(pairs) - 6
        out[name] = dict(pairs[-6:])
        if name == "conflicts":
            for key, group in out[name].items():
                if len(group) > 2:
                    omitted["conflicts." + key] = len(group) - 2
                    out[name][key] = [group[0], group[-1]]
    if omitted:
        out["omitted"] = omitted
    return out


def fanout(conn: sqlite3.Connection, topic_id: str, branch: str, event_id: int) -> int:
    version = branch_head(conn, topic_id, branch) + 1
    conn.execute("INSERT INTO feed VALUES(?,?,?,?)", (topic_id, branch, version, event_id))
    conn.execute(
        "UPDATE branches SET version=? WHERE topic_id=? AND branch=?",
        (version, topic_id, branch),
    )
    return version


def append_event(
    conn: sqlite3.Connection,
    topic_id: str,
    branch: str,
    client: str,
    args: Dict[str, Any],
    kind: str,
    digest: str,
    tz_mode: str,
) -> Tuple[int, int]:
    cursor = conn.execute(
        """INSERT INTO events(topic_id, branch, client, session_id, request_id, fingerprint,
           created, kind, subject, summary, evidence, next_step, reference, assignee)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            topic_id,
            branch,
            client,
            args["session_id"],
            args["request_id"],
            digest,
            clock(tz_mode),
            kind,
            args.get("subject", "topic"),
            args["summary"],
            args["evidence"],
            args.get("next_step", ""),
            args.get("reference", ""),
            args.get("assignee", ""),
        ),
    )
    event_id = int(cursor.lastrowid)
    if branch == PUBLIC:
        for row in conn.execute("SELECT branch FROM branches WHERE topic_id=?", (topic_id,)).fetchall():
            fanout(conn, topic_id, row[0], event_id)
        version = branch_head(conn, topic_id, PUBLIC)
        conn.execute("UPDATE topics SET version=?, dirty=1 WHERE topic_id=?", (version, topic_id))
    else:
        version = fanout(conn, topic_id, branch, event_id)
    return version, event_id


def verify_integrity(conn: sqlite3.Connection) -> str:
    check(conn.execute("PRAGMA quick_check").fetchone()[0] == "ok", "QUICK_CHECK_FAILED")
    check(not conn.execute("PRAGMA foreign_key_check").fetchall(), "FOREIGN_KEY_FAILED")
    check(
        not conn.execute(
            """SELECT 1 FROM branches b
               WHERE b.version <> (SELECT COUNT(*) FROM feed f WHERE f.topic_id=b.topic_id AND f.branch=b.branch)
                  OR (b.version > 0 AND b.version <> (SELECT MAX(version) FROM feed f WHERE f.topic_id=b.topic_id AND f.branch=b.branch))"""
        ).fetchone(),
        "BAD_FEED",
    )
    check(
        not conn.execute(
            """SELECT 1 FROM topics t JOIN branches b ON b.topic_id=t.topic_id
               WHERE t.version <> b.version AND (b.branch='@' OR t.mode<>'blind' OR t.revealed)"""
        ).fetchone(),
        "BAD_HEAD",
    )
    check(
        not conn.execute(
            """SELECT 1 FROM events e JOIN topics t ON e.topic_id=t.topic_id
               JOIN feed f ON f.event_id=e.event_id
               WHERE t.mode='blind' AND NOT t.revealed AND e.branch<>'@' AND f.branch<>e.branch"""
        ).fetchone(),
        "BAD_VISIBILITY",
    )
    return "ok"


class Store:
    def __init__(
        self,
        data: Path,
        views: Path,
        *,
        initialize: bool = False,
        lang: str = "en",
        tz: str = "local",
    ) -> None:
        check(lang in LANGUAGES, "BAD_CONFIG", field="lang")
        check(tz in ("local", "utc"), "BAD_CONFIG", field="tz")
        if os.name == "nt":
            from .winfiles import local_path, verify
            local_path(Path(data))
            local_path(Path(views))
        resolved_data = Path(data).expanduser().resolve()
        if not initialize:
            check(
                resolved_data.exists() and (resolved_data / "topics.sqlite3").exists(),
                "NOT_INITIALIZED",
                data_dir=str(resolved_data),
                hint="Check the selected data directory. Run 'topicboard init' for a new board, then retry.",
            )
        self.data = private_dir(resolved_data, create=initialize)
        self.views = Path(views).expanduser().resolve()
        self.lang = lang
        self.tz = tz
        self.path = self.data / "topics.sqlite3"
        for suffix in ("", "-wal", "-shm", "-journal"):
            sidecar = self.data / (self.path.name + suffix)
            if os.name == "nt":
                if os.path.lexists(sidecar):
                    try:
                        verify(sidecar)
                    except FileNotFoundError:
                        if not suffix:
                            raise
                continue
            check(not sidecar.is_symlink(), "UNSAFE_FILE", path=str(sidecar))
            if sidecar.exists():
                st = sidecar.stat()
                check(
                    sidecar.is_file()
                    and st.st_uid == os.getuid()
                    and not (st.st_mode & 0o077)
                    and st.st_nlink == 1,
                    "UNSAFE_FILE",
                    path=str(sidecar),
                    hint=f"Database file must be owned by you with mode 0600 (try: chmod 600 {sidecar}).",
                )
        existed = self.path.exists()
        check(
            existed or initialize,
            "NOT_INITIALIZED",
            data_dir=str(self.data),
            hint="Check the selected data directory. Run 'topicboard init' for a new board, then retry.",
        )
        uri = self.path.as_uri() + ("?mode=rw" if existed else "?mode=rwc")
        self.c = sqlite3.connect(uri, uri=True, isolation_level=None, timeout=8)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA foreign_keys=ON")
        self.c.execute("PRAGMA trusted_schema=OFF")
        if not existed:
            self.c.execute("PRAGMA journal_mode=WAL")
            self.c.executescript((BASE / "schema.sql").read_text(encoding="utf-8"))
        check(self.c.execute("PRAGMA user_version").fetchone()[0] == 1, "SCHEMA_MISMATCH")
        self.c.execute("PRAGMA synchronous=FULL")

    @classmethod
    def open(cls, data: Path, views: Optional[Path] = None) -> "Store":
        """Open an existing board using views/lang/tz from its config.json.

        `Store(...)` takes explicit settings; a caller that only knows the data
        directory would otherwise render English views with the default time
        zone and write views to the wrong place. An explicit `views` overrides
        the configured directory. A board created with `Store(initialize=True)`
        has no config.json yet, so like the CLI it falls back to the default
        views directory, English, local time.
        """
        from .config import default_views_dir, read_board_config

        cfg = read_board_config(data)
        target_views = views if views is not None else (cfg.get("views_dir") or default_views_dir())
        return cls(data, Path(target_views), lang=cfg.get("lang") or "en", tz=cfg.get("tz") or "local")

    def close(self) -> None:
        self.c.close()

    @contextmanager
    def tx(self, write: bool = True) -> Iterator[sqlite3.Connection]:
        self.c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield self.c
            self.c.commit()
        except BaseException:
            self.c.rollback()
            raise

    def create(
        self,
        topic_id: str,
        title: str,
        goal: str,
        scope: str,
        template: str,
        mode: str,
        visibility: str,
        owner: str,
        summary: str,
        evidence: str,
        next_step: str,
        members: Iterable[str],
    ) -> None:
        member_list = []
        for member in members:
            check_client_name(member)
            if member not in member_list:
                member_list.append(member)
        check(topic_id != "index.md", "RESERVED_TOPIC_ID", hint="Choose a name other than index.md.")
        check(owner in member_list, "BAD_TOPIC", detail="owner must be included in members")
        check(
            bool(re.fullmatch(ID, topic_id))
            and ".." not in topic_id
            and template in TEMPLATES
            and mode in MODES
            and visibility in VISIBILITIES,
            "BAD_TOPIC",
        )
        check(
            all(
                isinstance(val, str) and bool(val.strip()) and len(val) <= 300 and len(val.splitlines()) == 1
                for val in (title, goal, scope, summary, evidence, next_step)
            ),
            "BAD_TOPIC",
        )
        with self.tx() as conn:
            check(
                conn.execute("SELECT 1 FROM topics WHERE topic_id=?", (topic_id,)).fetchone() is None,
                "ALREADY_EXISTS",
            )
            conn.execute(
                """INSERT INTO topics(topic_id, title, goal, scope, template, mode, visibility, owner)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (topic_id, title.strip(), goal.strip(), scope.strip(), template, mode, visibility, owner),
            )
            for branch in [*member_list, PUBLIC]:
                conn.execute("INSERT INTO branches(topic_id, branch) VALUES(?,?)", (topic_id, branch))
            payload = {
                "session_id": "local-admin",
                "request_id": "local-create",
                "summary": summary.strip(),
                "evidence": evidence.strip(),
                "next_step": next_step.strip(),
            }
            append_event(
                conn,
                topic_id,
                PUBLIC,
                "local-admin",
                payload,
                "created",
                fingerprint("create", payload),
                self.tz,
            )

    def _list(self, conn: sqlite3.Connection, client: str, args: Dict[str, Any]) -> Dict[str, Any]:
        rows = conn.execute(
            """SELECT t.* FROM topics t JOIN branches b ON t.topic_id=b.topic_id
               WHERE b.branch=? AND (? OR NOT t.closed) ORDER BY t.topic_id""",
            (client, args.get("include_closed", False)),
        ).fetchall()
        items = []
        for topic in rows:
            if topic["visibility"] not in SHAREABLE:
                continue
            last = fetch_events(conn, topic["topic_id"], client, limit=1, last=True)[0]
            items.append(
                {
                    **{
                        key: topic[key]
                        for key in ("topic_id", "title", "mode", "owner", "closed", "revealed")
                    },
                    "version": last["version"],
                    "summary": last["summary"],
                    "updated": last["created"],
                }
            )
        return {"ok": True, "client": client, "topics": items}

    def _read(
        self,
        conn: sqlite3.Connection,
        topic: sqlite3.Row,
        client: str,
        args: Dict[str, Any],
        *,
        track: bool = True,
    ) -> Dict[str, Any]:
        topic_id = topic["topic_id"]
        cursor_key = (topic_id, client, args["session_id"])
        version = branch_head(conn, topic_id, client)
        is_delta = "since_version" in args or args.get("use_cursor", False)
        prev = conn.execute(
            "SELECT version FROM client_cursors WHERE topic_id=? AND client=? AND session_id=?",
            cursor_key,
        ).fetchone()
        since = args.get("since_version", prev[0] if prev else 0)
        check(0 <= since <= version, "INVALID_CURSOR", version=version)
        limit = args.get("limit", 5)
        if is_delta:
            history = fetch_events(conn, topic_id, client, after=since, limit=limit)
            end = history[-1]["version"] if history else since
        else:
            history = fetch_events(conn, topic_id, client, limit=limit, last=True)[::-1]
            end = version
        if track:
            conn.execute(
                """INSERT INTO client_cursors VALUES(?,?,?,?)
                   ON CONFLICT(topic_id, client, session_id)
                   DO UPDATE SET version=max(client_cursors.version, excluded.version)""",
                (*cursor_key, end),
            )
        out: Dict[str, Any] = {
            "ok": True,
            "client": client,
            "topic": topic_info(conn, topic),
            "version": version,
            "events": history,
            "next_since_version": end,
            "has_more": end < version,
        }
        if not is_delta:
            out["state"] = compact_state(compute_state(conn, topic, client))
        return out

    def read_snapshot(self, client: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Read without changing any session cursor or publishing Markdown."""
        check_client_name(client)
        validate("topic_read", args)
        check(not args.get("use_cursor"), "CURSOR_DISABLED")
        with self.tx(write=False) as conn:
            topic = authorize(conn, args["topic_id"], client)
            return self._read(conn, topic, client, args, track=False)

    def _mutate(
        self,
        conn: sqlite3.Connection,
        topic: sqlite3.Row,
        client: str,
        tool: str,
        args: Dict[str, Any],
    ) -> Dict[str, Any]:
        topic_id = topic["topic_id"]
        version = branch_head(conn, topic_id, client)
        digest = fingerprint(tool, args)
        existing = conn.execute(
            """SELECT e.fingerprint, f.version FROM events e JOIN feed f ON e.event_id=f.event_id
               WHERE e.topic_id=? AND e.client=? AND e.request_id=? AND f.branch=?""",
            (topic_id, client, args["request_id"], client),
        ).fetchone()
        if existing:
            check(existing[0] == digest, "REQUEST_REUSED")
            replayed: Dict[str, Any] = {"ok": True, "replayed": True,
                                        "version": existing[1], "current_version": version}
            if tool == "topic_checkpoint" and args.get("kind") in _CONFLICT_KINDS:
                # A retried write must look like the first response, otherwise a
                # caller polling for `conflict` treats the replay as clean.
                replayed["conflict"] = (
                    args.get("subject", "") in compute_state(conn, topic, client)["conflicts"]
                )
            return replayed

        check(not topic["closed"], "CLOSED")
        check(args["base_version"] == version, "VERSION_CONFLICT", version=version)

        who = ""
        sub = args.get("subject", "")
        if tool == "topic_checkpoint":
            kind = args["kind"]
            if kind == "brief":
                check(topic["owner"] == client, "OWNER_ONLY")
                check(is_blind(topic) and sub == "brief", "INVALID_BRIEF")
                check(
                    conn.execute(
                        "SELECT 1 FROM events WHERE topic_id=? AND branch<>? LIMIT 1",
                        (topic_id, PUBLIC),
                    ).fetchone()
                    is None,
                    "BRIEF_LOCKED",
                )
            elif is_blind(topic):
                check(
                    conn.execute(
                        "SELECT 1 FROM events WHERE topic_id=? AND kind='brief' LIMIT 1",
                        (topic_id,),
                    ).fetchone()
                    is not None,
                    "BRIEF_REQUIRED",
                    hint="Owner must post a shared brief (kind='brief', subject='brief') before members submit blind answers.",
                )
            if kind in ("decision", "resolution"):
                check(topic["owner"] == client, "OWNER_ONLY")
                check(not is_blind(topic), "BLIND_LOCKED")
            if kind == "resolution":
                st = compute_state(conn, topic, client)
                check(sub in st["conflicts"] or sub in st["blockers"], "NO_OPEN_ISSUE")
        else:
            check(topic["owner"] == client, "OWNER_ONLY")
            check(not is_blind(topic), "BLIND_LOCKED")
            if tool == "topic_assign":
                kind = "assignment"
                who = args["assignee"]
                old_assignment = conn.execute(
                    "SELECT assignee FROM assignments WHERE topic_id=? AND subject=?",
                    (topic_id, sub),
                ).fetchone()
                if who == "release":
                    check(old_assignment is not None, "NOT_ASSIGNED")
                else:
                    check(old_assignment is None, "ALREADY_ASSIGNED")
                    require_member(conn, topic_id, who)
            else:
                kind = "closed"
                st = compute_state(conn, topic, client)
                check(not st["conflicts"] and not st["blockers"], "OPEN_ISSUES")
                check(not st["assignments"], "ACTIVE_ASSIGNMENTS",
                      assignments=st["assignments"], version=version)

        target_branch = client if is_blind(topic) and kind != "brief" else PUBLIC
        new_version, event_id = append_event(
            conn, topic_id, target_branch, client, args, kind, digest, self.tz
        )
        if kind == "assignment":
            if who == "release":
                conn.execute("DELETE FROM assignments WHERE topic_id=? AND subject=?", (topic_id, sub))
            else:
                conn.execute("INSERT INTO assignments VALUES(?,?,?,?)", (topic_id, sub, who, event_id))
        if kind == "closed":
            conn.execute("UPDATE topics SET closed=1 WHERE topic_id=?", (topic_id,))

        out: Dict[str, Any] = {
            "ok": True,
            "replayed": False,
            "version": new_version,
            "current_version": new_version,
        }
        if kind in _CONFLICT_KINDS:
            out["conflict"] = sub in compute_state(conn, topic, client)["conflicts"]
        return out

    def call(
        self,
        client: str,
        tool: str,
        args: Dict[str, Any],
        *,
        can_render: bool = True,
    ) -> Dict[str, Any]:
        check_client_name(client)
        validate(tool, args)
        is_read = tool in ("topic_list", "topic_read")
        private = False
        if tool == "topic_handoff":
            with self.tx(write=False) as conn:
                return dict(handoff(conn, args["topic_id"], args["to"], self.lang, caller=client), client=client)
        with self.tx(tool != "topic_list") as conn:
            if tool == "topic_list":
                result = self._list(conn, client, args)
                dirty = any(
                    conn.execute(
                        "SELECT dirty FROM topics WHERE topic_id=?", (row["topic_id"],)
                    ).fetchone()[0]
                    for row in result["topics"]
                )
            else:
                topic = authorize(conn, args["topic_id"], client)
                if tool == "topic_read":
                    result = self._read(conn, topic, client, args)
                    dirty = bool(topic["dirty"])
                else:
                    result = self._mutate(conn, topic, client, tool, args)
                    private = is_blind(topic) and args.get("kind") != "brief"
                    dirty = not private and bool(
                        conn.execute(
                            "SELECT dirty FROM topics WHERE topic_id=?", (topic["topic_id"],)
                        ).fetchone()[0]
                    )
        result["client"] = client
        if not is_read and private:
            result["projection"] = "private"
        elif not dirty:
            result["projection"] = "ready"
        elif can_render:
            result["projection"] = self.flush()
        else:
            result["projection"] = "pending"
        return result

    def flush(self, force: bool = False) -> str:
        """Render the latest committed snapshot to read-only Markdown views."""
        try:
            from topicboard.renderer import publish

            with self.tx() as conn:
                if force:
                    conn.execute("UPDATE topics SET dirty=1")
                if force or conn.execute("SELECT 1 FROM topics WHERE dirty=1 LIMIT 1").fetchone():
                    publish(conn, self.views, lang=self.lang)
                    conn.execute("UPDATE topics SET dirty=0")
            return "ready"
        except Problem as exc:
            print(
                f"TopicBoard render pending ({exc.body.get('error')}): {exc.body}",
                file=sys.stderr,
            )
            return "pending"
        except Exception as exc:
            print(
                f"TopicBoard render pending ({type(exc).__name__}): {exc} [views_dir={self.views}]",
                file=sys.stderr,
            )
            return "pending"

    def branch_versions(self, topic_id: str) -> Dict[str, int]:
        rows = self.c.execute(
            "SELECT branch, version FROM branches WHERE topic_id=? AND branch<>? ORDER BY branch",
            (topic_id, PUBLIC),
        ).fetchall()
        check(len(rows) > 0, "NOT_FOUND")
        return {row[0]: int(row[1]) for row in rows}

    def check_reveal_ready(self, topic_id: str, expected: Dict[str, int]) -> Dict[str, int]:
        """Validate blind-mode reveal preconditions before taking a pre-reveal backup."""
        topic = authorize(self.c, topic_id, PUBLIC)
        check(is_blind(topic) and not topic["closed"], "NOT_BLIND")
        current = self.branch_versions(topic_id)
        check(expected == current, "VERSION_CONFLICT", versions=current)
        return current

    def reveal(self, topic_id: str, expected: Dict[str, int], evidence: str) -> str:
        """Local admin only. Never exposed through MCP."""
        check(
            isinstance(evidence, str)
            and bool(evidence.strip())
            and len(evidence) <= 200
            and len(evidence.splitlines()) == 1,
            "BAD_EVIDENCE",
        )
        with self.tx() as conn:
            topic = authorize(conn, topic_id, PUBLIC)
            check(is_blind(topic) and not topic["closed"], "NOT_BLIND")
            versions = dict(
                conn.execute(
                    "SELECT branch, version FROM branches WHERE topic_id=?", (topic_id,)
                ).fetchall()
            )
            current = {b: int(v) for b, v in versions.items() if b != PUBLIC}
            check(expected == current, "VERSION_CONFLICT", versions=current)
            hidden = conn.execute(
                "SELECT event_id FROM events WHERE topic_id=? AND branch<>? ORDER BY event_id",
                (topic_id, PUBLIC),
            ).fetchall()
            for row in hidden:
                for branch in versions:
                    seen = conn.execute(
                        "SELECT 1 FROM feed WHERE topic_id=? AND branch=? AND event_id=?",
                        (topic_id, branch, row[0]),
                    ).fetchone()
                    if not seen:
                        fanout(conn, topic_id, branch, row[0])
            conn.execute("UPDATE topics SET revealed=1 WHERE topic_id=?", (topic_id,))
            summary = (
                "已批准揭晓，各分支现可互阅。"
                if self.lang == "zh"
                else "Blind topic revealed by local admin; all branches are now shared."
            )
            payload = {
                "session_id": "local-admin",
                "request_id": "local-reveal",
                "summary": summary,
                "evidence": evidence.strip(),
            }
            append_event(
                conn,
                topic_id,
                PUBLIC,
                "local-admin",
                payload,
                "revealed",
                fingerprint("reveal", payload),
                self.tz,
            )
        return self.flush()

    def backup(self) -> Path:
        target = private_dir(self.data / "backups")
        prefix = clock(self.tz)[:19].replace(":", "-") + "-"
        fd, raw_path = tempfile.mkstemp(prefix=prefix, suffix=".partial", dir=target)
        os.close(fd)
        dest_conn = sqlite3.connect(raw_path)
        try:
            self.c.backup(dest_conn)
            dest_conn.execute("PRAGMA journal_mode=DELETE")
            verify_integrity(dest_conn)
        except BaseException:
            dest_conn.close()
            for suffix in ("", "-wal", "-shm", "-journal"):
                orphan = raw_path + suffix
                if os.path.lexists(orphan):
                    os.unlink(orphan)
            raise
        else:
            dest_conn.close()
            for suffix in ("-wal", "-shm", "-journal"):
                orphan = raw_path + suffix
                if os.path.lexists(orphan):
                    os.unlink(orphan)
        dest = Path(raw_path).with_suffix(".sqlite3")
        if os.name == "nt":
            from .winfiles import verify
            verify(Path(raw_path))
        os.chmod(raw_path, 0o400)
        os.rename(raw_path, dest)
        return dest
