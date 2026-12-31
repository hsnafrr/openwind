"""Ties everything together: one request at a time, one source of truth for its state."""
import json
import queue
import secrets
import subprocess
import threading
import time
from pathlib import Path

from . import config, win
from .brain import Brain, clean_env
from .guard import Guard, Stopped
from .overlay import Overlay
from .skills import Skills
from .store import Store
from .stt import Ear
from .tools import Refused, Tools
from .uia import UIA

PANEL_TITLE = "SkyDive panel"
APPROVAL_LIMIT = 300


class App:
    def __init__(self, cfg=None, extra_env=None):
        self.cfg = cfg or config.load()
        self.port = self.cfg["port"]
        self.key, self.cookie, self.mcp_token = (secrets.token_urlsafe(32) for _ in range(3))
        self.workdir = config.HOME / "work" if config.HOME != Path.home() / ".skydive" else Path.home() / "SkyDive"
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.listeners, self.listen_lock = [], threading.Lock()
        self.store = Store()
        self.skills = Skills(self.cfg["extra_skill_dirs"])
        self.free_dirs = [*self.skills.dirs, self.workdir]
        self.overlay, self.uia, self.ear = Overlay(), UIA(), Ear(self.cfg)
        self.guard = Guard(self._stopped)
        self.tools = Tools(self)
        self.brain = Brain(self, extra_env)
        self.task = None
        self.pending = None
        self.steps = []
        self.info = {"model": self.cfg["model"], "mcp": None}
        self.sending = threading.Lock()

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
                "settings": {k: self.cfg[k] for k in ("speak", "send_screen", "preview_ms", "model", "whisper_model")}}

    def log(self, kind, detail):
        self.store.log(self.task["id"] if self.task else None, kind, detail)

    def engine(self, model, mcp):
        self.info = {"model": model, "mcp": mcp}
        self.emit("state", self.state())

    # ---- the panel window ----------------------------------------------------------
    def is_panel(self, hwnd):
        return bool(hwnd) and win.title(hwnd).startswith(PANEL_TITLE)

    def panel(self, visible):
        for hwnd in win.windows():
            if self.is_panel(hwnd) and bool(win.user32.IsIconic(hwnd)) == visible:
                win.show_window(hwnd, visible)

    # ---- a request -------------------------------------------------------------------
    def send(self, text, screen=True, resume=None):
        text = text.strip()
        if not text:
            return
        with self.sending:
            if self.guard.busy:
                raise Refused("SkyDive is still working. Stop it first.")
            if not self.brain.idle.wait(6) or not self.tools.lock.acquire(timeout=6):
                raise Refused("The previous task is still closing. Try again in a moment.")
            self.tools.lock.release()
            body = text
            if text.startswith("/"):
                name, _, args = text[1:].partition(" ")
                body = f"The user ran the skill /{name}. Follow it.\n\n" + self.skills.load(name, args.strip())
            if resume and resume.get("session"):
                self.brain.kill()
                self.brain.session = resume["session"]
            self.tools.reset()
            self.steps = []
            tid = self.store.new_task(text)
            self.task = {"id": tid, "text": text, "status": "PLANNING"}
            self.guard.begin()
            self.emit("user", text)
            self.emit("state", self.state())
            notes = self.store.relevant(text)
            if notes:
                body += "\n\n<memory>\n" + "\n".join(f'- [{m["kind"]}] {m["content"]}' for m in notes) + "\n</memory>"
            try:
                image = win.screenshot() if screen else None
                if image:
                    w, h = win.view_size()
                    body += f"\n\n(The picture is the main screen now, {w}x{h}. SkyDive's own panel may cover part of it and hides when you act.)"
                self.brain.send(body, image)
            except Exception as e:
                self.turn_done(str(e), True)

    def resume(self, tid):
        old = self.store.task(tid)
        if not old:
            raise Refused("That task is gone")
        self.store.update_task(tid, status="RESUMED")
        self.send(f"Continue this interrupted task: {old['text']}\nFirst look at the screen to see what is already done. Do not repeat finished steps.",
                  True, old)

    def status(self, status, text=""):
        if self.task:
            self.task["status"] = status
            self.store.update_task(self.task["id"], status=status, session=self.brain.session or "")
        self.overlay.pill(f"{text}   ·   Esc or touch the mouse to stop" if text else None)
        self.emit("status", {"status": status, "text": text})

    def plan(self, steps):
        self.steps = steps
        self.log("plan", steps)
        self.emit("plan", steps)

    def turn_done(self, text, error):
        stopped, done = self.guard.stopped.is_set(), self.tools.finished
        if stopped:
            status, text = "CANCELLED", self.guard.reason
        elif error:
            status = "FAILED"
        elif done:
            status = {"done": "COMPLETED", "partial": "PARTIAL", "failed": "FAILED"}[done["status"]]
        else:
            status = "UNVERIFIED" if self.tools.actions else "ANSWERED"
        self.guard.end()
        self.overlay.pill(None)
        self.overlay.clear_target()
        if self.task:
            self.task["status"] = status
            self.store.update_task(self.task["id"], status=status, result=text[:4000], session=self.brain.session or "")
        self.panel(True)
        self.emit("done", {"status": status, "text": text, "error": error and not stopped, "report": done, "actions": self.tools.actions})

    def _stopped(self, reason):
        """Runs the instant a human touches something. Input is already blocked by then."""
        self.overlay.clear_target()
        self.overlay.pill(None)
        self.log("stop", reason)
        self.panel(True)
        self.emit("stopped", reason)
        self.brain.interrupt()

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
        """Opens Claude Code's own login in a terminal. SkyDive never sees the credentials."""
        exe = config.find_claude(self.cfg)
        if not exe:
            raise Refused("Claude Code was not found")
        subprocess.Popen([exe, "auth", "login"], env=clean_env(), creationflags=0x10)
