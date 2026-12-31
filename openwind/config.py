# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Settings and paths. Everything OpenWind stores lives in ~/.openwind."""
import json
import os
import shutil
from pathlib import Path

HOME = Path(os.environ.get("OPENWIND_HOME") or Path.home() / ".openwind")
DEFAULTS = {
    "port": 4787,
    "model": "sonnet",
    "claude_path": "",          # empty = find it automatically
    "use_api_key": False,       # False = never pass ANTHROPIC_API_KEY, so your plan login is used
    "preview_ms": 350,          # how long the target is shown before a click
    "type_ms": 15,              # pause between typed characters
    "max_actions": 60,          # mouse/keyboard actions allowed per request
    "whisper_model": "base",    # base is light, small is more accurate
    "language": "en",           # voice and replies: en, id, or auto = whichever you speak
    "voice": "fast",            # fast = a voice on this computer, natural = Microsoft's online voice
    "quiet_s": 10,              # after work it speaks only when you have been silent this long
    "speak": True,
    "send_screen": True,
    "mode": "act",              # act = does it, guide = only points
    "extra_skill_dirs": [],
}


def load():
    cfg = dict(DEFAULTS)
    try:
        saved = json.loads((HOME / "config.json").read_text("utf-8"))
        cfg.update({k: v for k, v in saved.items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return cfg


def save(cfg):
    HOME.mkdir(parents=True, exist_ok=True)
    (HOME / "config.json").write_text(json.dumps(cfg, indent=2), "utf-8")


def _version_key(path):
    for part in reversed(path.parts):
        bits = part.split(".")
        if len(bits) == 3 and all(b.isdigit() for b in bits):
            return tuple(map(int, bits))
    return (0, 0, 0)


def find_claude(cfg):
    """The official Claude Code binary: configured, on PATH, or bundled with Claude Desktop."""
    if cfg.get("claude_path") and Path(cfg["claude_path"]).is_file():
        return cfg["claude_path"]
    for guess in (shutil.which("claude.exe"), Path.home() / ".local/bin/claude.exe"):
        if guess and Path(guess).is_file():
            return str(guess)
    local, roaming = os.environ.get("LOCALAPPDATA", ""), os.environ.get("APPDATA", "")
    found = []
    for base, pattern in (
        (local, "Claude-Data/*/claude-code/*/*/claude.exe"),
        (local, "Claude-Data/*/claude-code/*/claude.exe"),
        (local, "Packages/Claude_*/LocalCache/Roaming/Claude/claude-code/*/claude.exe"),
        (roaming, "Claude/claude-code/*/claude.exe"),
        (roaming, "npm/node_modules/@anthropic-ai/claude-code/**/claude.exe"),
    ):
        if base:
            found += Path(base).glob(pattern)
    return str(max(found, key=_version_key)) if found else None
