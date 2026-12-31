# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Decides in code, not in the prompt, which actions need a human yes.

Each function returns None (go ahead), ("ask", why) or ("refuse", why).
"""
import re
from urllib.parse import urlsplit

_WORDS = r"""
send|reply|reply all|forward|post|publish|tweet|share|comment|submit|apply|confirm|place order|order now|
buy|buy now|pay|pay now|purchase|checkout|check out|subscribe|donate|transfer|withdraw|deposit|trade|sell|
delete|remove|erase|discard|empty|clear all|reset|format|uninstall|install|update now|run anyway|
allow|accept|agree|authorize|authorise|grant|approve|sign out|log out|sign up|create account|deactivate|
close account|block|unfollow|unsubscribe|merge|deploy|save changes|replace|overwrite|don't save|restart|shut down|
kirim|balas|teruskan|posting|unggah|terbitkan|bagikan|komentar|ajukan|konfirmasi|pesan sekarang|beli|
beli sekarang|bayar|langganan|donasi|tarik|jual|hapus|buang|kosongkan|setel ulang|copot|pasang|instal|izinkan|
terima|setuju|setujui|keluar|daftar|buat akun|nonaktifkan|blokir|simpan perubahan|timpa|jangan simpan|mulai ulang|matikan
""".replace("\n", "")
RISKY = re.compile(rf"(?<!\w)(?:{_WORDS})(?!\w)", re.I)
SAFE_FIELD = re.compile(r"address and search|search|find|cari|telusuri|alamat", re.I)
MESSAGING = re.compile(r"whatsapp|telegram|discord|slack|teams|messenger|instagram|gmail|outlook|mail|chat|direct|signal|line\b", re.I)
BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "arc.exe", "vivaldi.exe"}
TERMINALS = {"windowsterminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe", "openconsole.exe",
             "wezterm-gui.exe", "alacritty.exe", "mintty.exe", "bash.exe", "wsl.exe"}
RUNNABLE = re.compile(r"\.(exe|msi|bat|cmd|ps1|vbs|reg|scr|jar|lnk)\b", re.I)
SECRET_PATH = re.compile(r"(\.env\b|credential|\.ssh|id_rsa|id_ed25519|\.pem\b|\.pfx\b|\.jks\b|\.kdbx|token|secret|password|"
                         r"cookies|login data|wallet|\.npmrc|\.netrc|\.openwind)", re.I)
SECRET_TEXT = re.compile(r"(sk-[a-z0-9-]{16,}|gh[pousr]_\w{20,}|AKIA[0-9A-Z]{12,}|-----BEGIN|\b(?:\d[ -]?){13,19}\b|"
                         r"(password|passwd|kata sandi|\bpin\b|api[ _-]?key|secret)\s*(is|=|:|adalah)\s*\S+)", re.I)


def click(names, target, process, double=False, model_risky=False):
    for source in (names, target):
        hit = RISKY.search(source or "")
        if hit:
            return "ask", f'"{hit.group(0)}" can have an effect that is hard to undo'
    if double and RUNNABLE.search(f"{names} {target}"):
        return "ask", "this opens a program or script"
    if model_risky:
        return "ask", "Claude marked this step as risky"
    return None


def _enter(window, focus):
    name = (focus or {}).get("name", "")
    where = f'{window["title"]} {window["process"]}'
    if window["process"] in TERMINALS:
        return "ask", "Enter runs a command in a terminal"
    if focus and focus.get("type") != "edit" and RISKY.search(name):
        return "ask", f'Enter would press "{name[:60]}"'
    if SAFE_FIELD.search(name):
        return None
    if MESSAGING.search(where):
        return "ask", "Enter can send a message here"
    if window["process"] in BROWSERS:
        return "ask", "Enter can submit a form on a website"
    return None


def keys(combo, window, focus, model_risky=False):
    parts = {p.strip().lower() for p in combo.split("+")}
    if "enter" in parts or "return" in parts:
        if parts & {"ctrl", "control"}:
            return "ask", "Ctrl+Enter usually sends or submits"
        if "shift" not in parts:
            found = _enter(window, focus)
            if found:
                return found
    if parts & {"delete", "del"} and (focus or {}).get("type") != "edit":
        return "ask", "Delete can remove files or items"
    if parts & {"win", "windows"} and parts & {"r", "x", "l"}:
        return "ask", "this opens a system command window"
    if "alt" in parts and "f4" in parts:
        return "ask", "this closes a window and may lose unsaved work"
    if "space" in parts and focus and focus.get("type") != "edit" and RISKY.search(focus.get("name", "")):
        return "ask", f'Space would press "{focus["name"][:60]}"'
    return ("ask", "Claude marked this step as risky") if model_risky else None


def typing(text, window, focus, model_risky=False):
    if focus and focus.get("password"):
        return "refuse", "This is a password field. Ask the user to type it themselves."
    if SECRET_TEXT.search(text):
        return "refuse", "This looks like a password, key or card number. Ask the user to type it themselves."
    if window["process"] in TERMINALS:
        return "ask", "typing into a terminal"
    if "\n" in text:
        found = _enter(window, focus)
        if found:
            return found
    return ("ask", "Claude marked this step as risky") if model_risky else None


def url(value):
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "refuse", "Only http and https links can be opened"
    if len(parts.query) + len(parts.fragment) > 200:
        return "ask", "this link carries a lot of data in it"
    return None


def builtin(tool, args, free_dirs=()):
    """Claude Code's own tools: files, shell, web."""
    if tool == "WebSearch":
        return None
    if tool in ("Read", "Glob", "Grep"):
        path = str(args.get("file_path") or args.get("path") or "")
        flat = path.replace("\\", "/").lower()
        if SECRET_PATH.search(f"{path} {args.get('pattern', '')} {args.get('glob', '')}"):
            return "ask", "this file may hold secrets"
        if ".." not in flat and any(flat.startswith(str(d).replace("\\", "/").lower().rstrip("/") + "/") for d in free_dirs):
            return None
        return "ask", "reading outside the skills folder"
    return "ask", {"Bash": "runs a command on this computer", "Write": "writes a file", "Edit": "changes a file",
                   "WebFetch": "opens a web address"}.get(tool, f"uses {tool}")
