# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Ties everything together: one request at a time, one source of truth for its state."""
import json
import queue
import secrets
import subprocess
import threading
import time
from pathlib import Path

from . import config, instant, win
from .brain import Brain, clean_env
from .guard import Guard, Stopped
from .hands import Hands, Refused
from .mic import Mic
from .overlay import Overlay
from .skills import Skills
from .store import Store
from .stt import Ear
from .tools import Tools
from .uia import UIA

PANEL_TITLE = "OpenWind panel"
APPROVAL_LIMIT = 300
MAX_ROUNDS = 25


class Run:
    """One request: the commands still to do and what happened to the ones already done."""
    def __init__(self, text):
        self.text, self.q, self.started = text, queue.Queue(), time.monotonic()
        self.said, self.rounds, self.view, self.first = "", 0, None, None


class App:
    def __init__(self, cfg=None, extra_env=None):
        self.cfg = cfg or config.load()
        self.port = self.cfg["port"]
        self.key, self.cookie, self.mcp_token = (secrets.token_urlsafe(32) for _ in range(3))
        self.workdir = config.HOME / "work" if config.HOME != Path.home() / ".openwind" else Path.home() / "OpenWind"
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.listeners, self.listen_lock = [], threading.Lock()
        self.store = Store()
        self.skills = Skills(self.cfg["extra_skill_dirs"])
        self.free_dirs = [*self.skills.dirs, self.workdir]
        self.overlay, self.uia, self.ear = Overlay(), UIA(), Ear(self.cfg)
        self.guard = Guard(self._stopped, self._talk_key)
        self.mic = Mic(self._level)
        self.open_window, self.opened = lambda: None, -99
        self.queue = []  # requests that came in while another one was running
        self.recent = (-99, "")  # the last request that needed no model
        self.hands, self.tools = Hands(self), Tools(self)
        self.brain = Brain(self, extra_env)
        self.task = None
        self.pending = None
        self.steps = []
        self.info = {"model": self.cfg["model"], "mcp": None}
        self.sending = threading.Lock()
        self.current = None         # the Run in progress
        self.finished = threading.Event()
        self.finished.set()
        self.was_open = True        # was the panel on screen when the request started
        self.pressed = 0.0
        threading.Thread(target=self._housekeeping, daemon=True).start()

    # ---- events to the panel ----------------------------------------------------
    def listen(self):
        q = queue.Queue(500)
        with self.listen_lock:
            self.listeners.append(q)
        return q

    def unlisten(self, q):
        with self.listen_lock:
            self.listeners = [x for x in self.listeners if x is not q]

    def emit(self, kind, data=None):
        with self.listen_lock:
            for q in self.listeners:
                try:
                    q.put_nowait({"kind": kind, "data": data})
                except queue.Full:
                    pass

    def state(self):
        p = self.pending
        return {"task": self.task, "steps": self.steps, "pending": p and {k: p[k] for k in ("id", "kind", "text", "why")},
                "info": self.info, "skills": len(self.skills.items), "guard": self.guard.hooked,
                "voice": self.ear.available(), "busy": self.guard.busy,
                "settings": {k: self.cfg[k] for k in ("speak", "send_screen", "preview_ms", "model", "whisper_model", "mode", "language", "voice", "quiet_s")}}

    def log(self, kind, detail):
        self.store.log(self.task["id"] if self.task else None, kind, detail)

    def engine(self, model, mcp):
        self.info = {"model": model, "mcp": mcp}
        self.emit("state", self.state())

    # ---- the panel window ----------------------------------------------------------
    def is_panel(self, hwnd):
        return bool(hwnd) and win.title(hwnd).startswith(PANEL_TITLE)

    def _panel_window(self):
        return next((h for h in win.windows() if self.is_panel(h)), None)

    def panel(self, visible):
        hwnd = self._panel_window()
        if hwnd and bool(win.user32.IsIconic(win.W.HWND(hwnd))) == visible:
            win.show_window(hwnd, visible)
            if not visible:  # let the window behind take the keyboard before anyone types
                end = time.monotonic() + .5
                while self.is_panel(win.user32.GetForegroundWindow()) and time.monotonic() < end:
                    time.sleep(.02)

    def show_panel(self):
        """Brings the panel to the front, or opens it."""
        hwnd = self._panel_window()
        if hwnd:
            self.panel(True)
            win.activate(hwnd)
        elif time.monotonic() - self.opened > 8:  # Edge needs a moment, do not open two
            self.opened = time.monotonic()
            self.open_window()

    def _housekeeping(self):
        while True:
            time.sleep(60)
            self.brain.rest()

    # ---- a request -------------------------------------------------------------------
    def send(self, text, screen=True, resume=None):
        text = text.strip()
        if not text:
            return
        with self.sending:
            if self.guard.busy and not self.guard.stopped.is_set():
                if resume or len(self.queue) >= 20:
                    raise Refused("OpenWind is still working. Stop it first.")
                self.queue.append((text, screen))
                self.emit("queued", [t for t, _ in self.queue])
                return
            if not self.finished.wait(6) or not self.brain.idle.wait(6):
                raise Refused("The previous task is still closing. Try again in a moment.")
            body = text
            if text.startswith("/"):
                name, _, args = text[1:].partition(" ")
                body = f"The user ran the skill /{name}. Follow it.\n\n" + self.skills.load(name, args.strip())
            if resume and resume.get("session"):
                self.brain.kill()
                self.brain.session = resume["session"]
            self.hands.reset()
            self.hands.proved = True
            self.steps = []
            self.task = {"id": self.store.new_task(text), "text": text, "status": "PLANNING"}
            hwnd = self._panel_window()
            self.was_open = not hwnd or not win.user32.IsIconic(win.W.HWND(hwnd))
            run = self.current = Run(text)
            self.finished.clear()
            self.guard.begin()
            self.overlay.clear_target()
            self.emit("user", text)
            lines = None if resume or self.cfg["mode"] == "guide" else instant.match(text, self.hands)
            self.emit("state", self.state())
            threading.Thread(target=self._instant if lines else self._think, args=(run, lines or body, screen), daemon=True).start()

    def _instant(self, run, lines, _):
        """No model: the request was plain enough to act on directly."""
        self.hands.quick = True  # nobody needs the screen to settle, so do not wait for it
        try:
            notes = [self.hands.run(line) for line in lines]
            self.recent = (time.monotonic(), run.text)
            self.hands.report = {"status": "done" if self.hands.proved else "partial", "evidence": notes[-1]}
            self.finish(run, "", False, quick=True)
        except Stopped:
            self.finish(run, "", False)
        except Refused as e:
            self.finish(run, str(e), True)
        except Exception as e:
            self.finish(run, f"Internal error: {e}", True)

    def _think(self, run, body, screen):
        try:
            self.status("PLANNING", "Thinking")
            notes = self.store.relevant(run.text)
            if notes:
                body += "\n\n<memory>\n" + "\n".join(f'- [{m["kind"]}] {m["content"]}' for m in notes) + "\n</memory>"
            if time.monotonic() - self.recent[0] < 60:  # so "and now search for cats" makes sense to the model
                body = f'(Just before this the user said "{self.recent[1][:200]}" and OpenWind already did it.)\n{body}'
            self.recent = (-99, "")
            self._observe(run, body, screen)
            results, broken, acted = [], False, False
            while True:
                kind, data = run.q.get()
                self.guard.check()
                if kind == "line" and not broken:
                    before = self.hands.actions
                    if run.first is None:
                        run.first = time.monotonic() - run.started
                    try:
                        note = self.hands.run(data)
                        if data.split()[1].rstrip("!") in ("done", "partial", "failed") and (acted or self.hands.actions):
                            if acted or before != self.hands.actions:
                                self.hands.report = None
                                note = "Not counted yet: first look at the result below, then report"
                        results.append(f"- {note}")
                    except Refused as e:
                        broken = True
                        self.log("refused", f"{data[:120]}: {e}")
                        results.append(f"- {data.lstrip('> ')[:120]}: NOT DONE. {e} The rest of that reply was skipped.")
                    acted = acted or self.hands.actions != before
                elif kind == "end":
                    text, error = data
                    if error:
                        return self.finish(run, text, True)
                    if self.hands.report and not broken:
                        return self.finish(run, run.said, False)
                    if not (acted or broken or self.hands.asked_look or (results and not run.said.strip())):
                        return self.finish(run, run.said, False)
                    run.rounds += 1
                    if run.rounds > MAX_ROUNDS:
                        return self.finish(run, "This took too many rounds, so I stopped. Tell me how to go on.", True)
                    self.status("VERIFYING", "Checking the result")
                    report = "What happened:\n" + "\n".join(results)
                    look = screen or self.hands.asked_look
                    results, broken, acted, run.said, self.hands.asked_look = [], False, False, "", False
                    self._observe(run, report, look)
        except Stopped:
            self.finish(run, "", False)
        except Exception as e:
            self.brain.interrupt()
            self.finish(run, str(e) or type(e).__name__, True)

    def _observe(self, run, text, picture):
        """Sends text with the current screen: the numbered controls, and a picture if it changed."""
        box = {}
        reader = threading.Thread(target=lambda: box.update(table=self.hands.describe()), daemon=True)
        reader.start()
        image = None
        if picture:
            self.overlay.hide()
            try:
                view = win.thumb()
                if run.view is None or win.differs(run.view, view) > .001:
                    image, run.view = win.screenshot(), view
            finally:
                self.overlay.show()
        reader.join(3)
        self.guard.check()
        w, h = win.view_size()
        about = f"picture {w}x{h}" if image else "same picture as before" if picture else "no picture, the user turned it off"
        mode = "Mode: show me. Point and explain, never act.\n" if self.cfg["mode"] == "guide" else ""
        cover = " OpenWind's own panel may cover part of it and hides when you act." if image and self.hands.actions == 0 else ""
        self.brain.send(f"{text}\n\n{mode}<screen> ({about}.{cover})\n{box.get('table', 'The controls could not be read in time.')}\n</screen>", image)

    # ---- called by the brain while Claude writes ------------------------------------------
    def on_text(self, text):
        if self.current:
            self.current.said += text
            self.emit("delta", text)

    def on_line(self, line):
        if self.current:
            self.emit("cut")
            self.current.q.put(("line", line))

    def on_end(self, text, error):
        if self.current:
            self.current.q.put(("end", (text, error)))

    def resume(self, tid):
        old = self.store.task(tid)
        if not old:
            raise Refused("That task is gone")
        self.store.update_task(tid, status="RESUMED")
        self.send(f"Continue this interrupted task: {old['text']}\nFirst look at the screen to see what is already done. Do not repeat finished steps.",
                  self.cfg["send_screen"], old)

    def status(self, status, text=""):
        if self.task:
            self.task["status"] = status
            self.store.update_task(self.task["id"], status=status, session=self.brain.session or "")
        self.overlay.pill(text or None, "think" if status in ("PLANNING", "VERIFYING") else "work")
        self.emit("status", {"status": status, "text": text})

    def plan(self, steps):
        self.steps = steps
        self.log("plan", steps)
        self.emit("plan", steps)

    def finish(self, run, text, error, quick=False):
        stopped, report = self.guard.stopped.is_set(), self.hands.report
        if stopped:
            status, text = "CANCELLED", self.guard.reason
        elif error:
            status = "FAILED"
        elif report:
            status = {"done": "COMPLETED", "partial": "PARTIAL", "failed": "FAILED"}[report["status"]]
        else:
            status = "UNVERIFIED" if self.hands.actions else "ANSWERED"
        self.guard.end()
        if self.cfg["mode"] != "guide" or stopped:
            self.overlay.clear_target()
        text = text.strip()
        if self.task:
            self.task["status"] = status
            self.store.update_task(self.task["id"], status=status, result=text[:4000], session=self.brain.session or "")
        if self.was_open or status not in ("COMPLETED", "ANSWERED"):
            self.panel(True)
            self.overlay.pill(None)
        else:  # started with the talk key: answer where the user is looking
            self.overlay.pill(text or report and report["evidence"] or "Done", "done")
        self.emit("done", {"status": status, "text": text, "error": error and not stopped, "report": report, "quick": quick, "more": len(self.queue),
                           "actions": self.hands.actions, "seconds": round(time.monotonic() - run.started, 1)})
        self.current = None
        self.finished.set()
        if self.queue:
            threading.Thread(target=self._next, daemon=True).start()

    def _next(self):
        """Does everything the user asked for, in order, without coming back in between."""
        with self.sending:
            if self.guard.busy or not self.queue:
                return
            text, screen = self.queue.pop(0)
        try:
            self.send(text, screen)
        except Exception as e:
            self.emit("notice", str(e))
        self.emit("queued", [t for t, _ in self.queue])

    def _stopped(self, reason):
        """Runs the instant a human touches something. Input is already blocked by then."""
        self.queue.clear()
        self.emit("queued", [])
        if self.current:
            self.current.q.put(("stop", None))
        self.overlay.clear_target()
        self.overlay.pill(None)
        self.log("stop", reason)
        self.emit("stopped", reason)
        self.brain.interrupt()

    # ---- voice -------------------------------------------------------------------------------
    def _level(self, level):
        self.overlay.level = level
        self.emit("level", round(level, 3))

    def _talk_key(self, down):
        """Ctrl+Alt+Space: hold to talk, tap to open the panel."""
        if down:
            self.pressed = time.monotonic()
            self.listen_start()
        elif time.monotonic() - self.pressed < .3:
            self.mic.stop()
            self.ear.cancel()
            self.overlay.pill(None)
            self.emit("mic", False)
            hwnd = self._panel_window()
            if hwnd:
                win.activate(hwnd)
        else:
            self.listen_stop()

    def listen_start(self):
        try:
            if not self.ear.available():
                raise Refused("Voice needs: pip install faster-whisper")
            self.mic.start()
        except (Refused, OSError) as e:
            self.emit("notice", str(e))
            self.overlay.pill(str(e), "done")
            return
        self.emit("mic", True)
        self.overlay.pill("Listening", "listen")
        self.ear.follow(self.mic, self._partial)
        self.warm()

    def get_ready(self):
        """Loads the voice model and Claude Code at the start, so the first request is as quick as the rest."""
        self.warm()
        if self.ear.available():
            self.ear.warm()

    def warm(self):
        try:
            self.brain.warm()
        except (OSError, RuntimeError):
            pass

    def _partial(self, text):
        self.overlay.pill(text, "listen")
        self.emit("partial", text)

    def listen_stop(self):
        pcm = self.mic.stop()
        self.emit("mic", False)
        self.overlay.pill("Writing down what you said", "think")
        try:
            text, lang = self.ear.finish(pcm)
            if not text:
                raise Refused("I did not catch that")
            self.emit("heard", {"text": text, "language": lang})
            if self.pending and self.pending["kind"] == "question":
                self.emit("user", text)
                return self.answer(self.pending["id"], text)
            if self.pending:
                raise Refused("Use the buttons to allow or refuse")
            if text.lower().strip(" .!") in ("stop", "berhenti", "batal", "cancel"):
                self.guard.stop("You said stop")
                return self.overlay.pill(None)
            self.send(text, self.cfg["send_screen"])
        except Exception as e:
            self.emit("notice", str(e.args[0]) if e.args else "That did not work")
            self.overlay.pill(str(e.args[0]) if e.args else "That did not work", "done")

    def new_chat(self):
        if self.guard.busy:
            raise Refused("Stop the current task first")
        self.brain.reset()
        self.task, self.steps = None, []
        self.emit("state", self.state())

    # ---- waiting for the human -----------------------------------------------------------
    def _wait(self, kind, text, why, limit):
        was = self.task["status"] if self.task else "EXECUTING"
        self.guard.disarm()
        self.status("WAITING_APPROVAL", "Waiting for you")
        p = {"id": secrets.token_hex(8), "kind": kind, "text": text, "why": why, "event": threading.Event(), "answer": None}
        self.pending = p
        self.panel(True)
        self.emit("pending", {k: p[k] for k in ("id", "kind", "text", "why")})
        end = time.monotonic() + limit
        try:
            while not p["event"].wait(.1):
                self.guard.check()
                if time.monotonic() > end:
                    break
            self.guard.check()
        finally:
            self.pending = None
            self.emit("pending", None)
            if kind == "question" and not self.was_open:
                self.panel(False)
        self.status(was if was != "WAITING_APPROVAL" else "EXECUTING", "")
        return p["answer"]

    def approve(self, text, why):
        """Returns only if the user clicked Allow for exactly this action."""
        ok = self._wait("approve", text, why, APPROVAL_LIMIT) is True
        self.log("approved" if ok else "denied", text)
        if not ok:
            raise Refused("The user did not allow this. Do not try another way to do the same thing.")

    def question(self, text):
        return self._wait("question", text, "", 900) or "(no answer)"

    def answer(self, pid, value):
        p = self.pending
        if not p or not secrets.compare_digest(p["id"], str(pid)):
            raise Refused("That question is no longer open")
        p["answer"] = value is True if p["kind"] == "approve" else str(value)[:4000]
        p["event"].set()

    # ---- account ------------------------------------------------------------------------------
    def account(self):
        exe = config.find_claude(self.cfg)
        if not exe:
            return {"found": False, "loggedIn": False}
        r = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, encoding="utf-8", timeout=30,
                           env=clean_env(self.cfg["use_api_key"]), creationflags=0x08000000)
        try:
            data = json.loads(r.stdout)
        except ValueError:
            data = {}
        return {"found": True, "loggedIn": bool(data.get("loggedIn")), "plan": data.get("subscriptionType")}

    def login(self):
        """Opens Claude Code's own login in a terminal. OpenWind never sees the credentials."""
        exe = config.find_claude(self.cfg)
        if not exe:
            raise Refused("Claude Code was not found")
        subprocess.Popen([exe, "auth", "login"], env=clean_env(), creationflags=0x10)
