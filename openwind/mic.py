# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""The microphone through Windows' own waveIn: no browser permission, no extra package."""
import ctypes as C
import threading
import time
from array import array
from ctypes import wintypes as W

mm = C.WinDLL("winmm")
RATE, BLOCK = 16000, 800  # 50 ms


class FORMAT(C.Structure):
    _pack_ = 1
    _fields_ = [("tag", W.WORD), ("channels", W.WORD), ("rate", W.DWORD), ("bytes", W.DWORD), ("align", W.WORD), ("bits", W.WORD), ("extra", W.WORD)]


class HDR(C.Structure):
    _fields_ = [("data", C.c_void_p), ("length", W.DWORD), ("recorded", W.DWORD), ("user", C.c_size_t),
                ("flags", W.DWORD), ("loops", W.DWORD), ("next", C.c_void_p), ("reserved", C.c_size_t)]


mm.waveInOpen.argtypes = [C.POINTER(C.c_void_p), W.UINT, C.POINTER(FORMAT), C.c_size_t, C.c_size_t, W.DWORD]
for fn in ("waveInPrepareHeader", "waveInUnprepareHeader", "waveInAddBuffer"):
    getattr(mm, fn).argtypes = [C.c_void_p, C.POINTER(HDR), W.UINT]
for fn in ("waveInStart", "waveInReset", "waveInClose"):
    getattr(mm, fn).argtypes = [C.c_void_p]


def loudness(block):
    a = array("h", block)
    return (sum(v * v for v in a[::4]) / max(1, len(a) // 4)) ** .5 / 32768


class Mic:
    LIMIT = 90  # seconds

    def __init__(self, on_level, on_block=None):
        """on_block: hand every block over and keep nothing, for as long as it is on (hands-free)."""
        self.on_block = on_block
        self.on_level, self.on, self.blocks, self.thread, self.levels = on_level, False, [], None, []

    def start(self):
        if self.on:
            return
        if self.thread:
            self.thread.join(1)
        handle = C.c_void_p()
        fmt = FORMAT(1, 1, RATE, RATE * 2, 2, 16, 0)
        if mm.waveInOpen(C.byref(handle), 0xFFFFFFFF, C.byref(fmt), 0, 0, 0):
            raise OSError("The microphone is not available. Check Windows Settings, Privacy, Microphone.")
        self.blocks, self.levels, self.on = [], [], True
        self.thread = threading.Thread(target=self._record, args=(handle,), daemon=True)
        self.thread.start()

    def _record(self, handle):
        size, n = C.sizeof(HDR), 6
        bufs = [C.create_string_buffer(BLOCK * 2) for _ in range(n)]
        heads = [HDR(C.cast(b, C.c_void_p), BLOCK * 2) for b in bufs]
        for h in heads:
            mm.waveInPrepareHeader(handle, C.byref(h), size)
            mm.waveInAddBuffer(handle, C.byref(h), size)
        mm.waveInStart(handle)
        i = 0
        while self.on and len(self.blocks) < self.LIMIT * RATE // BLOCK:
            if not heads[i].flags & 1:
                time.sleep(.01)
                continue
            block = bufs[i].raw[:heads[i].recorded]
            if self.on_block:
                self.on_block(block)
            else:
                self.blocks.append(block)
                self.levels.append(loudness(block))
                self.on_level(self.levels[-1])
            mm.waveInAddBuffer(handle, C.byref(heads[i]), size)
            i = (i + 1) % n
        mm.waveInReset(handle)
        for h in heads:
            mm.waveInUnprepareHeader(handle, C.byref(h), size)
        mm.waveInClose(handle)
        self.on = False

    def pcm(self):
        return b"".join(self.blocks)

    def stop(self):
        self.on = False
        if self.thread:
            self.thread.join(1)
        return self.pcm()
