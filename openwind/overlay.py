# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Click-through drawings on top of the desktop: a gust that flies to the target, the frame around it,
and the pill that says what is going on. Nothing is drawn, and nothing runs, while there is nothing to show."""
import ctypes as C
import queue
import threading
import time
from ctypes import wintypes as W
from math import atan2, cos, hypot, pi, sin
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

from . import win

GOLD, NAVY, IVORY = (212, 175, 106), (10, 17, 40), (255, 252, 242)
u, g, BMI = win.user32, win.gdi32, win.BMI
WNDPROC = C.WINFUNCTYPE(C.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
u.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
u.DefWindowProcW.restype = C.c_ssize_t
u.CreateWindowExW.restype = W.HWND
u.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD] + [C.c_int] * 4 + [W.HWND, W.HMENU, W.HINSTANCE, C.c_void_p]
class WNDCLASS(C.Structure):
    _fields_ = [("style", W.UINT), ("proc", WNDPROC), ("a", C.c_int), ("b", C.c_int), ("inst", W.HINSTANCE),
                ("icon", W.HICON), ("cur", W.HANDLE), ("bg", W.HBRUSH), ("menu", W.LPCWSTR), ("name", W.LPCWSTR)]


class BLEND(C.Structure):
    _fields_ = [("op", C.c_ubyte), ("flags", C.c_ubyte), ("alpha", C.c_ubyte), ("fmt", C.c_ubyte)]


u.UpdateLayeredWindow.argtypes = [W.HWND, W.HDC, C.POINTER(W.POINT), C.POINTER(W.SIZE), W.HDC,
                                  C.POINTER(W.POINT), W.DWORD, C.POINTER(BLEND), W.DWORD]


def font(size):
    for name in ("seguisb.ttf", "segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(str(Path("C:/Windows/Fonts") / name), size)
        except OSError:
            continue
    return ImageFont.load_default()


def label(d, x, y, text, f):
    pad = f.size * .75
    w, h = d.textlength(text, f) + pad * 2, f.size * 2
    d.rounded_rectangle((x, y, x + w, y + h), h / 2, fill=NAVY + (242,))
    d.text((x + pad, y + h / 2), text, IVORY + (255,), f, anchor="lm")
    return w, h


def draw_target(start, rect, text, end=None):
    """A frame around the target and a label. A drag also gets an arrow. Returns image, x, y."""
    sw, sh = win.screen_size()
    k = sh / 1080
    f = font(round(19 * k) * 2)
    text = text if len(text) < 64 else text[:61] + "..."
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    lw, lh = (probe.textlength(text, f) + f.size * 1.5) / 2, f.size
    x0, y0, x1, y1 = rect
    lx = max(8, min(sw - lw - 8, (x0 + x1) / 2 - lw / 2))
    ly = y1 + 14 * k if y1 + 14 * k + lh < sh - 8 else max(8, y0 - lh - 14 * k)
    tip = end or ((x0 + x1) / 2, (y0 + y1) / 2)
    m = 24 * k
    if not end:
        start = tip
    xs, ys = [start[0], x0, x1, lx, lx + lw, tip[0]], [start[1], y0, y1, ly, ly + lh, tip[1]]
    bx, by = int(max(0, min(xs) - m)), int(max(0, min(ys) - m))
    bw, bh = int(min(sw, max(xs) + m)) - bx, int(min(sh, max(ys) + m)) - by
    img = Image.new("RGBA", (bw * 2, bh * 2))
    d = ImageDraw.Draw(img)

    def p(x, y):
        return (x - bx) * 2, (y - by) * 2

    d.rounded_rectangle((*p(x0 - 5, y0 - 5), *p(x1 + 5, y1 + 5)), 16 * k, fill=GOLD + (38,), outline=GOLD + (255,), width=round(6 * k))
    dx, dy = tip[0] - start[0], tip[1] - start[1]
    dist = hypot(dx, dy)
    if dist > 60 * k:
        ex, ey = tip
        a, s = atan2(dy, dx), 22 * k
        for col, wd in ((NAVY + (210,), 12 * k), (GOLD + (255,), 7 * k)):
            d.line((*p(*start), *p(ex - cos(a) * s * .7, ey - sin(a) * s * .7)), col, round(wd))
        d.polygon([p(ex, ey), p(ex - s * cos(a - .5), ey - s * sin(a - .5)), p(ex - s * cos(a + .5), ey - s * sin(a + .5))],
                  GOLD + (255,), NAVY + (210,))
    label(d, *p(lx, ly), text, f)
    return img.resize((bw, bh), Image.LANCZOS), bx, by


def draw_gust(points, k):
    """Three streaks along the path just flown, thinning towards the tail, and a bright head."""
    r = round(16 * k)
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    bx, by = int(min(xs)) - r, int(min(ys)) - r
    img = Image.new("RGBA", (int(max(xs)) + r - bx, int(max(ys)) + r - by))
    d, n = ImageDraw.Draw(img), len(points)
    for lane in (-1, 1, 0):
        prev = None
        for i, (x, y) in enumerate(points):
            j = min(i + 1, n - 1)
            a = atan2(points[j][1] - points[j - 1][1], points[j][0] - points[j - 1][0]) if n > 1 else 0
            t = i / max(1, n - 1)
            off = lane * 7 * k * (1 - t) * (.6 + .4 * sin(i * .9))
            here = (x - bx - sin(a) * off, y - by + cos(a) * off)
            if prev:
                d.line((*prev, *here), (GOLD if lane else IVORY) + (int(235 * t),), max(1, round((4.4 if not lane else 2.6) * k * t)))
            prev = here
    x, y = points[-1][0] - bx, points[-1][1] - by
    for size, col in ((9 * k, NAVY + (150,)), (6.5 * k, GOLD + (255,)), (3 * k, IVORY + (255,))):
        d.ellipse((x - size, y - size, x + size, y + size), col)
    return img, bx, by


class Pill:
    """Draws the text once and only the small wind sign again for each frame."""
    def __init__(self, text, kind):
        self.text, self.kind, self.levels = text, kind, [0.0] * 5
        sw, sh = win.screen_size()
        k = self.k = sh / 1080
        f = font(round(17 * k) * 2)
        probe = ImageDraw.Draw(Image.new("L", (1, 1)))
        lines, room = [""], 560 * k * 2
        for word in " ".join(text.split()).split(" "):
            if lines[-1] and probe.textlength(f"{lines[-1]} {word}", f) > room:
                lines.append("")
            lines[-1] = f"{lines[-1]} {word}".strip()
        if kind == "listen":
            lines = lines[-2:]  # the newest words matter most
        elif len(lines) > 4:
            lines = lines[:4]
            lines[-1] += " ..."
        lines = [line if probe.textlength(line, f) < room * 1.2 else line[:52] + "..." for line in lines]
        small = font(round(12.5 * k) * 2)
        hint = "Esc or touch the mouse to stop" if kind in ("work", "think") else ""
        gap, self.sign = f.size * .7, round(f.size * 1.5)
        w = max(probe.textlength(line, f) for line in lines) + (probe.textlength(hint, small) + gap if hint else 0)
        h = max(len(lines) * f.size * 1.35 + f.size * .95, f.size * 2.3)
        img = Image.new("RGBA", (int(w + self.sign + gap * 3), int(h)))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, img.width - 1, img.height - 1), min(h / 2, f.size * 1.15), fill=NAVY + (244,))
        x, y = gap * 1.2 + self.sign + gap * .6, h / 2 - (len(lines) - 1) * f.size * .675
        for i, line in enumerate(lines):
            d.text((x, y + i * f.size * 1.35), line, IVORY + (255,), f, anchor="lm")
        if hint:
            d.text((img.width - gap * 1.2, h / 2), hint, (163, 162, 148, 255), small, anchor="rm")
        self.base = img.resize((img.width // 2, img.height // 2), Image.LANCZOS)
        self.at = (sw - self.base.width) // 2, sh - self.base.height - round(64 * k)
        self.box = round(gap * .6), (self.base.height - self.sign // 2) // 2

    @property
    def moving(self):
        return self.kind in ("listen", "think", "work")

    def frame(self, t, level):
        s = self.sign
        sign = Image.new("RGBA", (s, s))
        d = ImageDraw.Draw(sign)
        if self.kind == "listen":
            self.levels = self.levels[1:] + [min(1, level * 9)]
            for i, v in enumerate(self.levels):
                x, h = s * (.1 + i * .2), s * (.07 + .4 * v)
                d.line((x, s / 2 - h, x, s / 2 + h), GOLD + (255,), max(2, round(s * .09)))
        else:
            speed = {"think": 3, "work": 6}.get(self.kind, 0)
            for i, (length, y) in enumerate(((.72, .28), (.95, .5), (.6, .72))):
                pts = [(s * (.02 + length * q / 10), s * (y + .055 * sin(q * .75 - t * speed + i * 1.7))) for q in range(11)]
                d.line(pts, (IVORY if i == 1 else GOLD) + (255,), max(2, round(s * .08)), joint="curve")
        img = self.base.copy()
        img.alpha_composite(sign.resize((s // 2, s // 2), Image.LANCZOS), self.box)
        return img, *self.at


class Overlay:
    def __init__(self):
        self.q, self.level, self.head = queue.Queue(), 0.0, None
        self.ready = threading.Event()
        threading.Thread(target=self._run, daemon=True, name="overlay").start()
        self.ready.wait(5)

    def _call(self, *job, wait=True):
        done = threading.Event()
        self.q.put((job, done))
        if wait:
            done.wait(3)

    def target(self, start, rect, text, end=None, keep=False):
        """Flies there and frames it. Returns once the gust is on its way, so the preview time covers the flight."""
        self._call("fly", (start, rect, text, end), wait=False)

    def pill(self, text, kind="work"):
        self._call("pill", (text, kind) if text else None, wait=False)

    def clear_target(self, wait=False):
        self._call("mark", None, wait=wait)

    def hide(self):
        """Leaves the screen for the instant OpenWind takes its own picture."""
        self._call("hide", None)

    def show(self):
        self._call("show", None, wait=False)

    def _run(self):
        self.proc = WNDPROC(lambda h, m, w, l: u.DefWindowProcW(h, m, w, l))
        cls = WNDCLASS(proc=self.proc, name="OpenWindOverlay")
        u.RegisterClassW(C.byref(cls))
        # layered | transparent | topmost | tool window | never activates
        self.wins = {n: u.CreateWindowExW(0x080800A8, "OpenWindOverlay", None, 0x80000000, 0, 0, 1, 1, None, None, None, None)
                     for n in ("mark", "gust", "pill")}
        self.on = dict.fromkeys(self.wins, False)
        self.now, self.flight, self.until, hidden = None, None, 0, False
        self.ready.set()
        msg = W.MSG()
        while True:
            while u.PeekMessageW(C.byref(msg), None, 0, 0, 1):
                u.DispatchMessageW(C.byref(msg))
            live = not hidden and (self.flight or self.now and self.now.moving)
            try:
                (kind, data), done = self.q.get(timeout=(.012 if self.flight else .045) if live else .25)
            except queue.Empty:
                kind = done = None
            try:
                if kind in ("hide", "show"):
                    hidden = kind == "hide"
                    for n, h in self.wins.items():
                        u.ShowWindow(h, 8 if not hidden and self.on[n] else 0)
                    if hidden:
                        C.windll.dwmapi.DwmFlush()
                elif kind == "pill":
                    if not data:
                        self.now = None
                        self._off("pill")
                    elif not self.now or (self.now.text, self.now.kind) != data:
                        self.now, self.until = Pill(*data), time.monotonic() + 3 + len(data[0]) * .05
                        if not hidden:
                            self._show("pill", self.now.frame(time.monotonic(), self.level))
                elif kind == "fly":
                    self._off("mark")
                    self._launch(*data)
                elif kind == "mark":
                    self.flight = None
                    self._off("mark")
                    self._off("gust")
                if not hidden and kind is None:
                    self._tick()
            except Exception:  # a drawing must never take the app down
                self.flight = None
            finally:
                if done:
                    done.set()

    def _off(self, name):
        if self.on[name]:
            self.on[name] = False
            u.ShowWindow(self.wins[name], 0)

    def _show(self, name, data):
        self._paint(self.wins[name], data, fade=not self.on[name] and name != "gust")
        self.on[name] = True

    def _launch(self, start, rect, text, end):
        x0, y0, x1, y1 = rect
        a, b = self.head or start, ((x0 + x1) / 2, (y0 + y1) / 2)
        far = hypot(b[0] - a[0], b[1] - a[1])
        bend = min(140, far * .22) * (1 if b[0] >= a[0] else -1)
        mid = (a[0] + b[0]) / 2 + (b[1] - a[1]) / (far or 1) * bend, (a[1] + b[1]) / 2 - (b[0] - a[0]) / (far or 1) * bend
        self.head = b
        self.flight = {"a": a, "m": mid, "b": b, "t": time.monotonic(), "for": min(.26, .1 + far / 6000), "mark": (start, rect, text, end)}

    def _tick(self):
        t = time.monotonic()
        if self.flight:
            fl = self.flight
            go = (t - fl["t"]) / fl["for"]
            if go >= 1:
                self.flight = None
                self._off("gust")
                self._show("mark", draw_target(*fl["mark"]))
            else:
                def at(v):
                    v = max(0, min(1, v))
                    v = .5 - cos(v * pi) / 2
                    return tuple((1 - v) ** 2 * p + 2 * v * (1 - v) * m + v * v * q for p, m, q in zip(fl["a"], fl["m"], fl["b"]))
                self._show("gust", draw_gust([at(go - .3 + .3 * i / 13) for i in range(14)], win.screen_size()[1] / 1080))
        elif self.now and self.now.moving:
            self._show("pill", self.now.frame(t, self.level))
        elif self.now and t > self.until:
            self.now = None
            self._off("pill")

    def _paint(self, hwnd, data, fade):
        img, x, y = data
        r, gr, b, a = img.split()
        raw = Image.merge("RGBA", [ImageChops.multiply(c, a) for c in (b, gr, r)] + [a]).tobytes()
        screen = u.GetDC(None)
        dc = g.CreateCompatibleDC(screen)
        bits = C.c_void_p()
        info = BMI(C.sizeof(BMI), img.width, -img.height, 1, 32, 0, 0, 0, 0, 0, 0)
        bmp = g.CreateDIBSection(dc, C.byref(info), 0, C.byref(bits), None, 0)
        C.memmove(bits, raw, len(raw))
        old = g.SelectObject(dc, bmp)
        size, src, dst = W.SIZE(img.width, img.height), W.POINT(0, 0), W.POINT(x, y)
        for alpha in ((60, 120, 180, 255) if fade else (255,)):
            u.UpdateLayeredWindow(hwnd, screen, C.byref(dst), C.byref(size), dc, C.byref(src), 0,
                                  C.byref(BLEND(0, 0, alpha, 1)), 2)
            u.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0053)
            if fade:
                time.sleep(.025)
        g.SelectObject(dc, old)
        g.DeleteObject(bmp)
        g.DeleteDC(dc)
        u.ReleaseDC(None, screen)
