# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""The few things Claude calls as real tools: memory, skills and approvals.

Everything that touches the screen goes through hands.py instead, because a tool call costs a
whole round trip and a command line does not.
"""
import json
import threading

from . import risk
from .guard import Stopped
from .hands import Refused

STOP_TEXT = "STOPPED BY THE USER ({}). Do nothing more. Wait for the next message."


def schema(props=None, required=()):
    return {"type": "object", "properties": props or {}, "required": list(required), "additionalProperties": False}


S = {"type": "string"}
SPEC = {
    "remember": ("Save something lasting about the user. Never secrets.",
                 schema({"kind": {"enum": ["fact", "preference", "event"]}, "content": S}, ["kind", "content"])),
    "recall": ("Search saved memories.", schema({"query": S}, ["query"])),
    "find_skill": ("Search the Claude Code skills installed on this computer.", schema({"query": S}, ["query"])),
    "use_skill": ("Load a skill's instructions, then follow them.", schema({"name": S, "args": S}, ["name"])),
    "permission": ("Internal: approval for Claude Code's own tools. Never call this yourself.",
                   {"type": "object", "properties": {"tool_name": S, "input": {"type": "object"}, "tool_use_id": S}}),
}


class Tools:
    def __init__(self, app):
        self.app, self.lock = app, threading.RLock()

    def listing(self):
        return [{"name": n, "description": d, "inputSchema": s} for n, (d, s) in SPEC.items()]

    def call(self, name, args):
        if name not in SPEC:
            return self._text(f"Unknown tool {name}", True)
        with self.lock:
            try:
                self.app.guard.check()
                return self._text(getattr(self, "t_" + name)(**args))
            except Stopped as e:
                if name == "permission":
                    return self._text(json.dumps({"behavior": "deny", "message": STOP_TEXT.format(e)}))
                return self._text(STOP_TEXT.format(e), True)
            except (Refused, ValueError, KeyError, TypeError, OSError) as e:
                self.app.log("refused", f"{name}: {e}")
                return self._text(f"NOT DONE: {e}", True)

    @staticmethod
    def _text(text, error=False):
        return {"content": [{"type": "text", "text": str(text)}], "isError": error}

    def t_remember(self, kind, content):
        self.app.store.remember(kind, content)
        self.app.emit("memory", content)
        return "Saved."

    def t_recall(self, query):
        found = self.app.store.relevant(query, 12)
        return "\n".join(f'[{m["kind"]}] {m["content"]}' for m in found) or "Nothing saved about that."

    def t_find_skill(self, query):
        found = self.app.skills.search(query)
        return "\n".join(f'{s["name"]}: {s["description"][:220]}' for s in found) or "No matching skill."

    def t_use_skill(self, name, args=""):
        text = self.app.skills.load(name, args)
        self.app.log("skill", name)
        return text

    # ---- Claude Code's own tools (files, shell, web) ------------------------------------
    def t_permission(self, tool_name="", input=None, tool_use_id=""):
        args = input or {}
        found = risk.builtin(tool_name, args, self.app.free_dirs)
        if found:
            shown = args.get("command") or args.get("file_path") or args.get("url") or json.dumps(args, ensure_ascii=False)
            if tool_name in ("Write", "Edit"):
                shown = f'{args.get("file_path")}\n\n{args.get("content") or args.get("new_string") or ""}'
            try:
                self.app.approve(f"{tool_name}: {str(shown)[:3000]}", found[1])
            except Refused as e:
                return json.dumps({"behavior": "deny", "message": str(e)})
        self.app.log("tool", f"{tool_name} {json.dumps(args, ensure_ascii=False)}")
        return json.dumps({"behavior": "allow", "updatedInput": args})

