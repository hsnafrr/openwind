# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Turns one command line into one physical action.

The model writes lines such as `>> click #4`. Each runs the moment it is complete, and
every one takes the same path: guard, risk rules, highlight, a last look at the target, act.
"""
import difflib
import json
import os
import re
import subprocess
import threading
import time

from . import config, risk, win


class Refused(Exception):
    pass


class Quoted(str):
    """An argument that was written in quotes, so `"4"` is a name and `4` is a number."""


LINE = re.compile(r"\s*>>\s*([a-z_]+)(!?)(?:\s+(.*))?$", re.S)
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[^\s"]+')


def parse(line):
    """`>> click! #4 "x"` -> ("click", True, ["#4", Quoted("x")])"""
    m = LINE.match(line)
    if not m:
        raise Refused(f"This is not a command: {line.strip()[:80]}")
    args = []
    for t in TOKEN.findall(m.group(3) or ""):
        if t.startswith('"'):
            try:
                t = Quoted(json.loads(t, strict=False))
            except ValueError:  # a Windows path with single backslashes
                t = Quoted(t[1:-1])
        args.append(t)
    return m.group(1), bool(m.group(2)), args


def norm(text):
    return " ".join(re.sub(r"[^\w]+", " ", (text or "").lower()).split())


def label(text, limit=120):
    return " ".join(str(text).split())[:limit]


class Hands:
    WAIT = 4.0  # how long a control named in advance may take to appear

    def __init__(self, app):
        self.app = app
        self.table, self.apps = [], {}
        self.scrolled = None
        self.returned = threading.Event()  # the user's clipboard is back
        self.returned.set()
        threading.Thread(target=self._list_apps, daemon=True).start()
        self.reset()

    def reset(self):
        self.actions, self.table, self.report, self.asked_look, self.quick = 0, [], None, False, False

    def run(self, line):
        """Runs one line and returns what to tell the model. Raises Refused or guard.Stopped."""
        self.app.guard.check()
        verb, risky, args = parse(line)
        fn = getattr(self, "v_" + verb, None)
        if not fn:
            raise Refused(f"There is no command called {verb}")
        if self.app.cfg["mode"] == "guide" and verb not in ("plan", "point", "look", "wait", "ask", "done", "partial", "failed"):
            raise Refused("Show me mode is on: OpenWind only points. Use point, and let the user click.")
        try:
            return fn(args, risky)
        except (IndexError, ValueError, TypeError) as e:
            raise Refused(f"{verb}: {e}") from e

    # ---- what is on screen -----------------------------------------------------------
    def work_window(self):
        """The window the user means: the front one, or the first behind OpenWind's own panel."""
        front = win.user32.GetForegroundWindow()
        if front and not self.app.is_panel(front):
            return front
        for h in win.windows():
            if not self.app.is_panel(h) and not win.user32.IsIconic(win.W.HWND(h)):
                return h
        return 0

    def read(self, timeout=1.5):
        hwnd = self.work_window()
        items = self.app.uia.elements([*win.popups(hwnd), hwnd], timeout=timeout) if hwnd else None
        return items or []

    def describe(self):
        """Refreshes the numbered table and returns it as text for the model."""
        self.table = self.read()
        hwnd = self.work_window()
        lines = []
        for n, e in enumerate(self.table, 1):
            x0, y0, x1, y1 = e["rect"]
            vx, vy = win.to_view((x0 + x1) // 2, (y0 + y1) // 2)
            value = f' = "{e["value"]}"' if e.get("value") and not risk.SECRET_TEXT.search(e["value"]) else ""
            lines.append(f'#{n} {e["kind"]} "{e["name"][:80]}"{value} ({vx},{vy})')
        head = f'Front window: "{win.title(hwnd)}" ({win.process_name(hwnd)})' if hwnd else "No window is open."
        return head + "\n" + ("\n".join(lines) or "This window does not list its controls. Use the picture and coordinates.")

    # ---- finding the target ----------------------------------------------------------
    def _named(self, name, items):
        want = norm(name)
        exact = [e for e in items if norm(e["name"]) == want]
        hits = exact or [e for e in items if want and norm(e["name"]).startswith(want)]
        solid = [e for e in hits if e["kind"] != "text"]
        return solid or hits

    def _find(self, args):
        """First argument(s) -> (x, y, what it is called, expected element or None), and the rest."""
        first = args[0]
        if isinstance(first, Quoted):
            end = time.monotonic() + self.WAIT
            while True:
                hits = self._named(first, self.read())
                if len(hits) == 1 or (hits and len({e["rect"] for e in hits}) == 1):
                    return self._centre(hits[0]), args[1:]
                if len(hits) > 1:
                    raise Refused(f'{len(hits)} controls are called "{first}". Use a # number from the list.')
                if time.monotonic() > end:
                    raise Refused(f'Nothing called "{first}" appeared')
                self.app.guard.sleep(.12)
        if first.startswith("#"):
            n = int(first[1:])
            if not 1 <= n <= len(self.table):
                raise Refused(f"There is no {first} in the latest list")
            return self._centre(self.table[n - 1]), args[1:]
        x, y = win.to_screen(int(float(first)), int(float(args[1])))
        rest = args[2:]
        name = rest.pop(0) if rest and isinstance(rest[0], Quoted) else "this spot"
        return (x, y, label(name), None), rest

    @staticmethod
    def _centre(e):
        x0, y0, x1, y1 = e["rect"]
        return (x0 + x1) // 2, (y0 + y1) // 2, label(e["name"] or e["kind"]), e

    def _pointer(self, x, y):
        """Identity and frame of what is under a point right now."""
        el = self.app.uia.at(x, y) or {}
        r = el.get("rect")
        sw, sh = win.screen_size()
        fits = r and 0 < r[2] - r[0] < sw * .5 and 0 < r[3] - r[1] < sh * .3
        return el, (r if fits else (x - 24, y - 24, x + 24, y + 24))

    def _not_panel(self, x, y):
        if self.app.is_panel(win.window_at(x, y)["hwnd"]):
            raise Refused("OpenWind's own panel covers that spot, and only the user may click it")

    # ---- the one path every physical action takes ------------------------------------
    def _act(self, say, verdict, do, rect=None, end=None, same=None, settle=True):
        """verdict(): risk result, evaluated on the live screen. same(): identity of the target."""
        app, g = self.app, self.app.guard
        if self.actions >= app.cfg["max_actions"]:
            raise Refused(f"The limit of {app.cfg['max_actions']} actions for one request is reached. Report what is done so far.")
        app.panel(False)
        app.status("EXECUTING", say)
        g.arm()
        before = same() if same else None
        found = verdict()
        if found and found[0] == "refuse":
            raise Refused(found[1])
        settle = settle and not self.quick
        try:
            if rect:
                app.overlay.target(win.cursor(), rect(), say, end)
            if found:
                app.approve(say, found[1])
                app.panel(False)
                app.status("EXECUTING", say)
                g.sleep(.25)
                g.arm()
            elif rect:
                g.sleep(app.cfg["preview_ms"] / 1000)
            g.check()
            if same and same() != before:
                raise Refused("The target changed just before the action. Look again.")
            app.overlay.clear_target(wait=True)  # or its own disappearance would look like the app reacting
            view = win.thumb() if settle else None
            self.actions += 1
            app.log("action", say)
            started = time.monotonic()
            do()
        finally:
            app.overlay.clear_target()
        if settle:
            self._settle(view)
        app.emit("step", {"text": say, "ms": round((time.monotonic() - started) * 1000)})
        return f"{say}: sent"

    def _settle(self, before, limit=1.1, least=.12):
        """Goes on as soon as the screen has answered and stopped moving, instead of after a fixed pause."""
        g, start, last, moved = self.app.guard, time.monotonic(), before, False
        while (took := time.monotonic() - start) < limit:
            g.sleep(.03)
            now = win.thumb()
            moved = moved or win.differs(before, now) > .002
            if win.differs(last, now) < .002 and took > (least if moved else .3):
                return moved
            last = now
        return moved

    # ---- mouse -----------------------------------------------------------------------
    def _click(self, args, risky, button="left", double=False, verb="Click"):
        (x, y, name, expected), rest = self._find(args)
        self._not_panel_or_hide(x, y)
        box = {}

        def same():
            self._not_panel(x, y)
            box["el"], box["rect"] = self._pointer(x, y)
            here = win.window_at(x, y)
            if expected:
                seen, want = norm(box["el"].get("names") or box["el"].get("name")), norm(expected["name"])
                if here["hwnd"] != win.user32.GetAncestor(win.W.HWND(expected["hwnd"]), 2) or (seen and want and seen not in want and want not in seen):
                    raise Refused(f'"{name}" is not at its old place any more. Look again.')
                box["rect"] = expected["rect"]
            return here["hwnd"], box["el"].get("names")

        def do():
            down, up = win.BUTTONS[button]
            win.move(x, y)
            self.app.guard.sleep(.02)
            for _ in range(2 if double else 1):
                try:
                    win.mouse_event(down)
                finally:
                    win.mouse_event(up)

        known = lambda: " | ".join(filter(None, (box["el"].get("names") or box["el"].get("name"), (expected or {}).get("name"))))
        out = self._act(f"{verb} {name}", lambda: risk.click(known(), name, win.window_at(x, y)["process"], double, risky),
                        do, rect=lambda: box["rect"], same=same)
        return out, rest, expected or {"kind": box["el"].get("type"), "name": name}

    def _not_panel_or_hide(self, x, y):
        if self.app.is_panel(win.window_at(x, y)["hwnd"]):
            self.app.panel(False)
            self.app.guard.sleep(.3)
            self._not_panel(x, y)

    def v_click(self, args, risky):
        return self._click(args, risky)[0]

    def v_double(self, args, risky):
        return self._click(args, risky, double=True, verb="Double-click")[0]

    def v_right(self, args, risky):
        return self._click(args, risky, button="right", verb="Right-click")[0]

    def v_drag(self, args, risky):
        a, b = win.to_screen(int(args[0]), int(args[1])), win.to_screen(int(args[2]), int(args[3]))
        name = label(args[4]) if len(args) > 4 else "from here to there"
        self._not_panel_or_hide(*a)
        self._not_panel_or_hide(*b)
        box = {}

        def same():
            self._not_panel(*a)
            self._not_panel(*b)
            box["from"], box["rect"] = self._pointer(*a)
            box["to"] = self._pointer(*b)[0]
            return win.window_at(*a)["hwnd"], win.window_at(*b)["hwnd"], box["from"].get("names"), box["to"].get("names")

        def do():
            win.move(*a)
            self.app.guard.sleep(.06)
            win.mouse_event(2)
            try:
                for i in range(1, 21):
                    win.move(round(a[0] + (b[0] - a[0]) * i / 20), round(a[1] + (b[1] - a[1]) * i / 20))
                    self.app.guard.sleep(.012)
            finally:
                win.mouse_event(4)

        def verdict():
            to = box["to"].get("names") or ""
            if "recycle bin" in to.lower():
                return "ask", "this moves something to the Recycle Bin"
            return risk.click(to, name, "", False, risky)

        return self._act(f"Drag {name}", verdict, do, rect=lambda: box["rect"], end=b, same=same)

    def v_scroll(self, args, risky):
        way, rest = args[0].lower(), args[1:]
        if way not in ("up", "down", "left", "right"):
            raise Refused("Scroll up, down, left or right")
        n = max(1, min(30, int(rest.pop(0)))) if rest and rest[0].isdigit() else 4
        if rest:
            x, y = self._find(rest)[0][:2]
        else:
            x0, y0, x1, y1 = win.rect(self.work_window())
            sw, sh = win.screen_size()
            x, y = (max(0, x0) + min(sw, x1)) // 2, (max(0, y0) + min(sh, y1)) // 2
        self._not_panel_or_hide(x, y)

        def do():
            win.move(x, y)
            for _ in range(n):
                win.wheel(1 if way in ("up", "right") else -1, way in ("left", "right"))
                self.app.guard.sleep(.012)

        self.scrolled = way, n
        return self._act(f"Scroll {way}", lambda: self._not_panel(x, y), do)

    # ---- keyboard --------------------------------------------------------------------
    def _keyboard(self, say, verdict, do, **kw):
        box = {}

        def same():
            front = win.foreground()
            if not front["hwnd"] or self.app.is_panel(front["hwnd"]):
                behind = self.work_window()
                if not behind:
                    raise Refused("No app has the keyboard. Open or click one first.")
                win.activate(behind)
                self.app.guard.sleep(.12)
                front = win.foreground()
                if front["hwnd"] != behind:
                    raise Refused("No app has the keyboard. Click the field you want first.")
            box["win"], box["el"] = front, self.app.uia.focused() or {}
            return front["hwnd"], box["el"].get("name"), box["el"].get("type")

        return self._act(say, lambda: verdict(box["win"], box["el"]), lambda: do(box["win"]["hwnd"]), same=same, **kw)

    def _write(self, text, hwnd):
        for i, ch in enumerate(text):
            self.app.guard.check()
            if i % 8 == 0 and win.user32.GetForegroundWindow() != hwnd:
                raise Refused(f"Another window took the keyboard after {i} characters. Look again.")
            if ch in "\n\t":
                vk = win.VK["enter" if ch == "\n" else "tab"]
                win.key_event(vk)
                win.key_event(vk, True)
                plain = True
            else:
                plain = win.char_event(ch)
            win.ready(hwnd)
            time.sleep(self.app.cfg["type_ms"] / 1000 if plain else .12)
            win.ready(hwnd)

    PASTE_FROM = 4  # characters; pasting is both quicker and safer than typing

    def _paste(self, text, hwnd):
        """Puts the text in at once and gives the user their clipboard back. False if that cannot be done cleanly."""
        self.returned.wait(1.5)
        try:
            saved = win.clipboard_read()
            if saved is None:
                return False
            win.clipboard_write([(13, (text.replace("\n", "\r\n") + "\0").encode("utf-16-le"))], private=True)
        except OSError:
            return False
        mine = win.user32.GetClipboardSequenceNumber()
        self.returned.clear()

        def give_back():
            time.sleep(.7)  # the app reads the clipboard in its own time
            try:
                if win.user32.GetClipboardSequenceNumber() == mine:  # unless the user copied something meanwhile
                    win.clipboard_write(saved)
            except OSError:
                pass
            self.returned.set()

        threading.Thread(target=give_back, daemon=True).start()
        self.app.guard.check()
        if win.user32.GetForegroundWindow() != hwnd:
            raise Refused("Another window took the keyboard. Look again.")
        self._chord(win.parse_keys("ctrl+v"))
        return True

    def v_type(self, args, risky, replace=False):
        if not isinstance(args[0], Quoted):
            _, args, el = self._click(args, risky, verb="Focus")
            if replace and el["kind"] not in ("edit", "combo", "password field"):
                raise Refused("fill only works on a single field. Use click and type.")
        text = args[0].replace("\r\n", "\n")
        if not text or len(text) > 5000:
            raise Refused("Text must be 1 to 5000 characters")

        def do(hwnd):
            if replace:
                self._chord(win.parse_keys("ctrl+home"))  # older apps do not know ctrl+a
                self._chord(win.parse_keys("ctrl+shift+end"))
            terminal = win.foreground()["process"] in risk.TERMINALS
            if len(text) < self.PASTE_FROM or terminal or not self._paste(text, hwnd):
                self._write(text, hwnd)
                note.append(" key by key, some apps lose letters that way, so check the text")

        note = []
        out = self._keyboard(f'Type "{label(text, 200)}"', lambda w, e: risk.typing(text, w, e, risky), do)
        return out + "".join(note if len(text) >= self.PASTE_FROM else [])

    def v_fill(self, args, risky):
        if isinstance(args[0], Quoted) and len(args) < 2:
            raise Refused("fill needs a field first")
        if isinstance(args[0], Quoted):  # fill "Search" "text"
            hits = [e for e in self._named(args[0], self.read()) if e["kind"] in ("edit", "combo")]
            if len(hits) != 1:
                raise Refused(f'No single field is called "{args[0]}"')
            self.table.append(hits[0])
            args = [f"#{len(self.table)}", *args[1:]]
        return self.v_type(args, risky, replace=True)

    def _chord(self, codes):
        held = []
        try:
            for vk in codes:
                win.key_event(vk)
                held.append(vk)
        finally:
            for vk in reversed(held):
                win.key_event(vk, True)

    def v_press(self, args, risky):
        keys = args[0]
        times = max(1, min(30, int(args[1]))) if len(args) > 1 else 1
        codes = win.parse_keys(keys)

        def do(_):
            if 0x11 in codes or 0x2D in codes:
                self.returned.wait(1.5)
            for i in range(times):
                if i:
                    self.app.guard.sleep(.03)
                self._chord(codes)

        return self._keyboard(f"Press {keys}" + (f" {times} times" if times > 1 else ""), lambda w, e: risk.keys(keys, w, e, risky), do)

    def v_media(self, args, _):
        """Volume and playback keys belong to Windows, so no window needs the keyboard."""
        vk = {k: win.VK[k] for k in ("volumeup", "volumedown", "mute", "playpause", "nexttrack", "prevtrack")}[args[0]]
        n = 5 if args[0].startswith("volume") else 1
        return self._act(f"Press {args[0]}", lambda: None, lambda: [self._chord([vk]) for _ in range(n)], settle=False)

    # ---- opening things --------------------------------------------------------------
    def _list_apps(self):
        """Start menu names, from the last run at once and from Windows a moment later."""
        cache = config.HOME / "apps.json"
        try:
            self.apps = json.loads(cache.read_text("utf-8"))
        except (OSError, ValueError):
            pass
        try:
            raw = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                                 capture_output=True, timeout=40, creationflags=0x08000000).stdout.decode("utf-8", "replace")
            data = json.loads(raw)
            self.apps = {a["Name"]: a["AppID"] for a in (data if isinstance(data, list) else [data])}
            cache.write_text(json.dumps(self.apps, ensure_ascii=False), "utf-8")
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            pass

    ALIAS = {"kalkulator": "calculator", "pengaturan": "settings", "setelan": "settings", "chrome": "google chrome", "edge": "microsoft edge",
             "vscode": "visual studio code", "vs code": "visual studio code", "explorer": "file explorer", "folder": "file explorer",
             "file manager": "file explorer", "kamera": "camera", "catatan": "notepad", "foto": "photos", "jam": "clock", "toko": "microsoft store"}

    def app_named(self, name, strict=False):
        want = norm(name)
        for w in dict.fromkeys((self.ALIAS.get(want, want), want)):
            exact = [n for n in self.apps if norm(n) == w]
            if exact:
                return exact[0]
        if strict:
            starts = [n for n in self.apps if norm(n).startswith(want + " ")]
            if len(starts) == 1:
                return starts[0]
            if starts or len(want) < 6:
                return None
            near = difflib.get_close_matches(want, {norm(n): n for n in self.apps}, 1, .85)  # "calculatur", as heard
            return next((n for n in self.apps if near and norm(n) == near[0]), None)
        hits = sorted((n for n in self.apps if want and want in norm(n)), key=lambda n: (not norm(n).startswith(want), len(n)))
        return hits[0] if hits else None

    def _launch(self, say, verdict, do):
        was = win.user32.GetForegroundWindow()
        known = set(win.windows())
        self._act(say, verdict, do, settle=False)
        g, end, new = self.app.guard, time.monotonic() + 8, None
        while time.monotonic() < end:
            g.sleep(.05)
            front = win.user32.GetForegroundWindow()
            if front and front != was and win.title(front) and not self.app.is_panel(front):
                break
            new = next((h for h in win.windows() if h not in known and not self.app.is_panel(h)), None)
            if new:  # opened behind the others
                g.sleep(.25)
                if win.user32.GetForegroundWindow() != new:
                    win.activate(new)
                break
        else:
            if win.user32.GetForegroundWindow() == was:
                return f"{say}: sent, but no new window came to the front", False
        if not self.quick:
            self._settle(win.thumb(), 2.5, .2)
        return f'{say}: "{win.foreground()["title"]}" is in front', True

    def v_open(self, args, _):
        name = " ".join(args)
        hit = self.app_named(name)
        if not hit:
            raise Refused(f'No installed app matches "{name}"')
        text, self.proved = self._launch(f"Open {hit}", lambda: None,
                                         lambda: os.startfile("shell:AppsFolder\\" + self.apps[hit]))
        return text

    def v_url(self, args, _):
        url = args[0] if "://" in args[0] else "https://" + args[0]
        text, self.proved = self._launch(f"Open {url[:120]}", lambda: risk.url(url), lambda: os.startfile(url))
        return text

    # ---- looking, pointing, talking --------------------------------------------------
    def v_look(self, args, _):
        self.asked_look = True
        return "Here is the screen"

    def v_wait(self, args, _):
        """`wait 2` or `wait "text"`"""
        if isinstance(args[0], Quoted):
            want, end = norm(args[0]), time.monotonic() + 10
            while not any(want in norm(e["name"]) or want in norm(e.get("value")) for e in self.read()):
                if time.monotonic() > end:
                    raise Refused(f'"{args[0]}" did not appear')
                self.app.guard.sleep(.15)
        else:
            self.app.guard.sleep(max(0, min(10, float(args[0]))))
        self.asked_look = True
        return "Waited"

    def v_point(self, args, _):
        (x, y, name, el), rest = self._find(args)
        text = label(rest[0] if rest else name, 90)
        self._not_panel_or_hide(x, y)
        r = el["rect"] if el else self._pointer(x, y)[1]
        self.app.overlay.target(win.cursor(), r, text, keep=True)
        self.app.emit("step", {"text": f"Look at {name}: {text}" if text != name else f"Look at {name}", "ms": None})
        self.app.guard.sleep(min(5, 1.6 + len(text) * .04))
        return f"Pointed at {name}"

    def v_plan(self, args, _):
        self.app.plan([label(s, 140) for s in args[:8]])
        return "The user can see the plan"

    def v_ask(self, args, _):
        self.asked_look = True
        return f"The user answered: {self.app.question(' '.join(args)[:600])}"

    def _report(self, status, args):
        text = " ".join(args).strip()
        if len(text.split()) < 3:
            raise Refused("Say what you saw on screen that proves it")
        self.report = {"status": status, "evidence": text[:600]}
        return "Reported"

    def v_done(self, args, _):
        return self._report("done", args)

    def v_partial(self, args, _):
        return self._report("partial", args)

    def v_failed(self, args, _):
        return self._report("failed", args)
