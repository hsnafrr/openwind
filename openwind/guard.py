# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""The emergency brake.

Low-level hooks see every mouse and keyboard event before apps do. Events that do
not carry OpenWind's stamp came from a human (or another program) and stop the task.
"""
import ctypes as C
import threading
import time
from ctypes import wintypes as W

from . import win

LRESULT = C.c_ssize_t
HOOK = C.WINFUNCTYPE(LRESULT, C.c_int, W.WPARAM, W.LPARAM)
win.user32.SetWindowsHookExW.argtypes = [C.c_int, HOOK, W.HINSTANCE, W.DWORD]
win.user32.SetWindowsHookExW.restype = C.c_void_p
win.user32.CallNextHookEx.argtypes = [C.c_void_p, C.c_int, W.WPARAM, W.LPARAM]
win.user32.CallNextHookEx.restype = LRESULT
win.user32.GetAsyncKeyState.restype = C.c_short


class MSLL(C.Structure):
    _fields_ = [("pt", W.POINT), ("mouseData", W.DWORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("extra", win.ULONG_PTR)]


class KBLL(C.Structure):
    _fields_ = [("vk", W.DWORD), ("scan", W.DWORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("extra", win.ULONG_PTR)]


class Stopped(Exception):
    pass


class Guard:
    JITTER = 6  # pixels; below this a bumped desk is not a human

    def __init__(self, on_stop, on_talk=lambda down: None):
        self.on_talk = on_talk
        self.talking = False
        self.on_stop = on_stop
        self.stopped = threading.Event()
        self.busy = False      # a request is running: Esc works
        self.armed = False     # OpenWind holds the mouse: any touch works
        self.anchor = win.cursor()
        self.last_human = 0.0
        self.reason = ""
        self.ready = threading.Event()
        self.hooked = False
        threading.Thread(target=self._pump, daemon=True, name="guard").start()
        self.ready.wait(5)

    # ---- called for each event -------------------------------------------------
    def mouse(self, x, y, moved, stamped):
        if stamped:
            self.anchor = (x, y)
            return
        self.last_human = time.monotonic()
        if self.armed:
            far = abs(x - self.anchor[0]) > self.JITTER or abs(y - self.anchor[1]) > self.JITTER
            if not moved or far:
                self.stop("You touched the mouse")

    def key(self, vk, stamped):
        if stamped:
            return
        self.last_human = time.monotonic()
        if vk == 0x1B and self.busy:
            self.stop("You pressed Esc")
        elif self.armed:
            self.stop("You touched the keyboard")

    def talk_key(self, down):
        """Hold Ctrl+Alt+Space to talk. Returns True when the key belongs to OpenWind."""
        held = lambda vk: win.user32.GetAsyncKeyState(vk) & 0x8000
        if down and not self.talking and not (held(0x11) and held(0x12)):
            return False
        if down == self.talking:
            return self.talking
        self.talking = down
        threading.Thread(target=self.on_talk, args=(down,), daemon=True).start()
        return True

    # ---- control ---------------------------------------------------------------
    def begin(self):
        self.stopped.clear()
        self.reason = ""
        self.busy, self.armed = True, False

    def end(self):
        self.busy = self.armed = False

    def stop(self, reason):
        if self.stopped.is_set() or not self.busy:
            return
        self.reason = reason
        self.armed = False
        self.stopped.set()
        threading.Thread(target=self.on_stop, args=(reason,), daemon=True).start()

    def check(self):
        if self.stopped.is_set() or not self.busy:
            raise Stopped(self.reason or "No task is running")
        # Second line of defence, in case Windows silently dropped the hook.
        if self.armed:
            x, y = win.cursor()
            if abs(x - self.anchor[0]) > self.JITTER or abs(y - self.anchor[1]) > self.JITTER:
                self.stop("You touched the mouse")
                raise Stopped(self.reason)

    def sleep(self, seconds):
        self.check()
        self.stopped.wait(seconds)
        self.check()

    def arm(self, still=0.35, limit=20):
        """Take the mouse only once the human has let go of it."""
        if not self.hooked:
            raise Stopped("The emergency stop is not active, so OpenWind will not touch the mouse")
        self.check()
        if self.armed:
            return
        end = time.monotonic() + limit
        while self.talking or time.monotonic() - self.last_human < still:
            if self.talking:
                end = time.monotonic() + limit  # let them finish their sentence
            if time.monotonic() > end:
                raise Stopped("You are still using the mouse")
            self.sleep(0.02)
        self.anchor = win.cursor()
        self.armed = True

    def disarm(self):
        self.armed = False

    # ---- hook thread -----------------------------------------------------------
    def _pump(self):
        def on_mouse(code, wp, lp):
            if code == 0:
                e = C.cast(lp, C.POINTER(MSLL)).contents
                self.mouse(e.pt.x, e.pt.y, wp == 0x200, e.extra == win.MAGIC)
            return win.user32.CallNextHookEx(None, code, wp, lp)

        def on_key(code, wp, lp):
            if code == 0:
                e = C.cast(lp, C.POINTER(KBLL)).contents
                down = wp in (0x100, 0x104)
                if e.vk == 0x20 and self.talk_key(down):
                    return 1  # Ctrl+Alt+Space is ours: apps never see the space
                if down:
                    self.key(e.vk, e.extra == win.MAGIC)
            return win.user32.CallNextHookEx(None, code, wp, lp)

        self._refs = HOOK(on_mouse), HOOK(on_key)
        a = win.user32.SetWindowsHookExW(14, self._refs[0], None, 0)
        b = win.user32.SetWindowsHookExW(13, self._refs[1], None, 0)
        self.hooked = bool(a and b)
        self.ready.set()
        msg = W.MSG()
        while win.user32.GetMessageW(C.byref(msg), None, 0, 0) > 0:
            pass
