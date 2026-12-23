"""One-shot event receipts for a locally authorized Windows relay.

Never interprets board text, starts a process, or posts an acknowledgement.
The OS notification only invalidates the snapshot. Recheck the exact event.
"""
from __future__ import annotations

import json
import os
import re
import time
from contextlib import contextmanager

from .policy import ID, PUBLIC, Problem, check, check_client_name
from .storage import authorize, branch_head, private_dir, require_member


@contextmanager
def changes(root):
    check(os.name == "nt", "WINDOWS_REQUIRED")
    from .winfiles import _bind, _kernel, ct, wt

    first = _bind(_kernel, "FindFirstChangeNotificationW", wt.HANDLE, wt.LPCWSTR, wt.BOOL, wt.DWORD)
    advance = _bind(_kernel, "FindNextChangeNotification", wt.BOOL, wt.HANDLE)
    wait = _bind(_kernel, "WaitForSingleObject", wt.DWORD, wt.HANDLE, wt.DWORD)
    close = _bind(_kernel, "FindCloseChangeNotification", wt.BOOL, wt.HANDLE)
    # The publisher atomically replaces files in the local Markdown tree.
    handle = first(str(root), True, 0x01 | 0x02 | 0x10)
    check(handle not in (None, ct.c_void_p(-1).value), "WATCH_FAILED")
    try:
        def wait_once(ms):
            status = wait(handle, ms)
            if status == 258:  # WAIT_TIMEOUT
                return False
            check(status == 0 and advance(handle), "WATCH_FAILED")
            return True
        yield wait_once
    finally:
        close(handle)


def snapshot(db, opt, *, initial=False):
    """Only approved metadata can leave the board. Never return free text."""
    check(0 < opt.after < 2147483647 and 1 <= opt.timeout <= 600, "BAD_LIMIT")
    check_client_name(opt.source)
    check_client_name(opt.to)
    check(opt.source != opt.to, "SAME_CLIENT")
    for label in (opt.topic_id, opt.subject, opt.request_id):
        check(re.fullmatch(ID, label) and ".." not in label, "BAD_VALUE")
    check(opt.kind in ("progress", "verified"), "BAD_VALUE")
    with db.tx(write=False) as conn:
        topic = authorize(conn, opt.topic_id, opt.to)
        require_member(conn, opt.topic_id, opt.source)
        check(topic["mode"] == "relay", "RELAY_REQUIRED")
        check(not topic["closed"], "CLOSED")
        version = branch_head(conn, opt.topic_id, PUBLIC)
        if initial:
            check(version == opt.after, "BASE_CHANGED", version=version)
        if version == opt.after:
            return None
        check(version == opt.after + 1, "VERSION_CONFLICT", version=version)
        row = conn.execute(
            "SELECT e.created FROM feed f JOIN events e "
            "ON e.topic_id=f.topic_id AND e.event_id=f.event_id "
            "WHERE f.topic_id=? AND f.branch=? AND f.version=? AND e.client=? "
            "AND e.kind=? AND e.subject=? AND e.request_id=?",
            (opt.topic_id, PUBLIC, version, opt.source, opt.kind, opt.subject, opt.request_id),
        ).fetchone()
        check(row is not None, "EVENT_MISMATCH", version=version)
        return dict(ok=True, status="matched", topic_id=opt.topic_id, version=version,
                    source=opt.source, to=opt.to, kind=opt.kind, subject=opt.subject,
                    request_id=opt.request_id, created=row["created"])


def receive(db, opt):
    if opt.check:
        result = snapshot(db, opt)
        check(result is not None, "NOT_READY")
        return result
    # Subscribe first, then check the baseline. No lost wakeup between the two.
    with changes(private_dir(db.views, create=False)) as wait_once:
        snapshot(db, opt, initial=True)
        deadline = time.monotonic() + opt.timeout
        print(json.dumps(dict(status="armed", topic_id=opt.topic_id, version=opt.after)), flush=True)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not wait_once(max(1, int(remaining * 1000))):
                raise Problem("WAIT_TIMEOUT")
            result = snapshot(db, opt)
            check(time.monotonic() <= deadline, "WAIT_TIMEOUT")
            if result is not None:
                return result
