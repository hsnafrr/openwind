# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Finds the Claude Code skills and slash commands installed on this computer."""
import difflib
import re
from pathlib import Path

from .store import words

CLAUDE = Path.home() / ".claude"


def parse(path):
    """(name, description, body) of a SKILL.md or command file."""
    text = path.read_text("utf-8", errors="replace").lstrip("\ufeff")
    meta, body = {}, text
    m = re.match(r"---\s*\n(.*?)\n---\s*(?:\n|$)", text, re.S)
    if m:
        body, key = text[m.end():], None
        for line in m.group(1).splitlines():
            top = re.match(r"([\w-]+):\s*(.*)", line)
            if top:
                key, value = top.group(1).lower(), top.group(2).strip()
                meta[key] = "" if value in (">", "|", ">-", "|-", ">+", "|+") else value.strip("\"'")
            elif key and line.startswith((" ", "\t")):
                meta[key] = f"{meta[key]} {line.strip()}".strip()
    default = path.parent.name if path.name.upper() == "SKILL.MD" else path.stem
    return meta.get("name") or default, meta.get("description", ""), body


class Skills:
    def __init__(self, extra=(), root=CLAUDE):
        self.dirs = [root / "skills", root / "commands", root / "plugins", *map(Path, extra)]
        self.items = {}
        self.scan()

    def scan(self):
        items = {}
        files = [*self.dirs[0].glob("*/SKILL.md"), *self.dirs[1].rglob("*.md"), *self.dirs[2].glob("**/SKILL.md")]
        for d in self.dirs[3:]:
            files += d.glob("**/SKILL.md")
        for f in files:
            try:
                name, description, _ = parse(f)
            except OSError:
                continue
            items.setdefault(name.lower(), {"name": name, "description": description, "path": str(f)})
        self.items = dict(sorted(items.items()))

    def search(self, query, limit=12):
        want = words(query.replace("-", " ").replace("/", " "))
        if not want:
            return list(self.items.values())[:limit]
        scored = []
        for s in self.items.values():
            name, text = words(s["name"].replace("-", " ")), words(s["description"])
            score = 4 * len(want & name) + len(want & text) + sum(2 for w in want if any(n.startswith(w) for n in name - want))
            if score:
                scored.append((-score, s["name"], s))
        return [s for *_, s in sorted(scored, key=lambda x: x[:2])[:limit]]

    def load(self, name, args=""):
        """The skill's instructions, ready to hand to Claude."""
        s = self.items.get(name.lower().lstrip("/"))
        if not s:
            near = difflib.get_close_matches(name.lower(), self.items, 3, .5)
            raise KeyError(f'There is no skill called "{name}".' + (f" Close: {', '.join(near)}." if near else ""))
        body = parse(Path(s["path"]))[2]
        if "$ARGUMENTS" in body:
            body = body.replace("$ARGUMENTS", args)
        elif args:
            body += f"\n\nARGUMENTS: {args}"
        return f"Base directory for this skill: {Path(s['path']).parent}\n\n{body}"
