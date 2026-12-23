"""Server-side capability restrictions for one local MCP connection."""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass

from .policy import ID, TOOLS, check


def add_scope_args(parser):
    parser.add_argument("--topic", help="Limit every MCP operation to this one topic (read by default).")
    parser.add_argument("--access", choices=("read", "checkpoint"),
                        help="Limit tools to read, or read plus non-administrative checkpoints. Requires --topic.")
    parser.add_argument("--receipts", action="store_true",
                        help="Record local connection metadata without prompt or response text. Requires --topic.")


@dataclass(frozen=True)
class Scope:
    topic: str
    access: str = "read"

    def __post_init__(self):
        check(isinstance(self.topic, str) and re.fullmatch(ID, self.topic)
              and ".." not in self.topic, "BAD_TOPIC")
        check(self.access in ("read", "checkpoint"), "BAD_ACCESS")

    @classmethod
    def from_args(cls, args):
        topic = getattr(args, "topic", None)
        access = getattr(args, "access", None)
        if topic is None:
            check(not (access or getattr(args, "receipts", False) or getattr(args, "app", None) == "workbuddy"),
                  "SCOPE_REQUIRED", hint="Use --topic ID to pin this configuration to one approved topic.")
            return None
        return cls(topic, access or "read")

    def tools(self):
        allowed = {"topic_read"}
        if self.access == "checkpoint":
            allowed.add("topic_checkpoint")
        tools = [copy.deepcopy(t) for t in TOOLS if t["name"] in allowed]
        for t in tools:
            props = t["inputSchema"]["properties"]
            props["topic_id"]["enum"] = [self.topic]
            props.pop("use_cursor", None)
            if "kind" in props:
                props["kind"]["enum"] = list(self.kinds)
                t["description"] = "Save one non-administrative checkpoint on the approved topic."
        return tools

    kinds = ("progress", "proposal", "verified", "blocker")

    def require(self, name, arguments):
        check(isinstance(arguments, dict) and arguments.get("topic_id") == self.topic, "OUT_OF_SCOPE")
        if name == "topic_read":
            check("use_cursor" not in arguments, "CURSOR_DISABLED")
        else:
            check(name == "topic_checkpoint" and self.access == "checkpoint"
                  and arguments.get("kind") in self.kinds, "OUT_OF_SCOPE")
