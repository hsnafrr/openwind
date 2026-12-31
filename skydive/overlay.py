"""Click-through drawings on top of the desktop: the target highlight and the status pill."""
import ctypes as C
import queue
import threading
import time
from ctypes import wintypes as W
from math import atan2, cos, hypot, sin
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

from . import win

GOLD, NAVY, IVORY = (212, 175, 106), (10, 17, 40), (255, 252, 242)
u, g = win.user32, win.gdi32
WNDPROC = C.WINFUNCTYPE(C.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
u.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
u.DefWindowProcW.restype = C.c_ssize_t
u.CreateWindowExW.restype = W.HWND
u.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD] + [C.c_int] * 4 + [W.HWND, W.HMENU, W.HINSTANCE, C.c_void_p]
u.GetDC.restype = W.HDC
u.ReleaseDC.argtypes = [W.HWND, W.HDC]
g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [W.HDC], W.HDC
g.SelectObject.argtypes, g.SelectObject.restype = [W.HDC, C.c_void_p], C.c_void_p
g.DeleteObject.argtypes, g.DeleteDC.argtypes = [C.c_void_p], [W.HDC]
g.CreateDIBSection.restype = C.c_void_p
g.CreateDIBSection.argtypes = [W.HDC, C.c_void_p, W.UINT, C.POINTER(C.c_void_p), W.HANDLE, W.DWORD]


class WNDCLASS(C.Structure):
    _fields_ = [("style", W.UINT), ("proc", WNDPROC), ("a", C.c_int), ("b", C.c_int), ("inst", W.HINSTANCE),
                ("icon", W.HICON), ("cur", W.HANDLE), ("bg", W.HBRUSH), ("menu", W.LPCWSTR), ("name", W.LPCWSTR)]


class BMI(C.Structure):
    _fields_ = [("size", W.DWORD), ("w", W.LONG), ("h", W.LONG), ("planes", W.WORD), ("bits", W.WORD),
                ("comp", W.DWORD), ("img", W.DWORD), ("x", W.LONG), ("y", W.LONG), ("used", W.DWORD), ("imp", W.DWORD)]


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


def label(d, x, y, text, f, dot=True):
    pad = f.size * .7
    w = d.textlength(text, f) + pad * 2 + (f.size if dot else 0)
    h = f.size * 2.1
    d.rounded_rectangle((x, y, x + w, y + h), h / 2, fill=NAVY + (245,), outline=GOLD + (255,), width=max(2, f.size // 12))
    if dot:
        r = f.size * .28
        d.ellipse((x + pad, y + h / 2 - r, x + pad + 2 * r, y + h / 2 + r), fill=GOLD + (255,))
    d.text((x + pad + (f.size if dot else 0), y + h / 2), text, IVORY + (255,), f, anchor="lm")
    return w, h


def draw_target(start, rect, text, end=None):
    """Arrow from the cursor to the target, a frame around it and a label. Returns image, x, y."""
    sw, sh = win.screen_size()
    k = sh / 1080
    f = font(round(19 * k) * 2)
    text = text if len(text) < 64 else text[:61] + "..."
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    lw, lh = (probe.textlength(text, f) + f.size * 2.4) / 2, f.size * 1.05
    x0, y0, x1, y1 = rect
    lx = max(8, min(sw - lw - 8, (x0 + x1) / 2 - lw / 2))
    ly = y1 + 14 * k if y1 + 14 * k + lh < sh - 8 else max(8, y0 - lh - 14 * k)
    tip = end or ((x0 + x1) / 2, (y0 + y1) / 2)
    m = 24 * k
    xs, ys = [start[0], x0, x1, lx, lx + lw, tip[0]], [start[1], y0, y1, ly, ly + lh, tip[1]]
    bx, by = int(max(0, min(xs) - m)), int(max(0, min(ys) - m))
    bw, bh = int(min(sw, max(xs) + m)) - bx, int(min(sh, max(ys) + m)) - by
    img = Image.new("RGBA", (bw * 2, bh * 2))
    d = ImageDraw.Draw(img)

    def p(x, y):
        return (x - bx) * 2, (y - by) * 2

    d.rounded_rectangle((*p(x0 - 5, y0 - 5), *p(x1 + 5, y1 + 5)), 16 * k, fill=GOLD + (46,), outline=GOLD + (255,), width=round(7 * k))
    # Stop the arrow at the frame, so it never covers the thing it points to.
    dx, dy = tip[0] - start[0], tip[1] - start[1]
    dist = hypot(dx, dy)
    if dist > 60 * k:
        t = 1.0
        if not end:
            hx, hy = (x1 - x0) / 2 + 12 * k, (y1 - y0) / 2 + 12 * k
            t = 1 - min(hx / abs(dx) if dx else 9, hy / abs(dy) if dy else 9)
        if t > .05:
            ex, ey = start[0] + dx * t, start[1] + dy * t
            a, s = atan2(dy, dx), 22 * k
            for col, wd in ((NAVY + (210,), 12 * k), (GOLD + (255,), 7 * k)):
                d.line((*p(*start), *p(ex - cos(a) * s * .7, ey - sin(a) * s * .7)), col, round(wd))
            d.polygon([p(ex, ey), p(ex - s * cos(a - .5), ey - s * sin(a - .5)), p(ex - s * cos(a + .5), ey - s * sin(a + .5))],
                      GOLD + (255,), NAVY + (210,))
    label(d, *p(lx, ly), text, f)
    return img.resize((bw, bh), Image.LANCZOS), bx, by


def draw_pill(text):
    sw, sh = win.screen_size()
    k = sh / 1080
    f = font(round(17 * k) * 2)
    text = text if len(text) < 90 else text[:87] + "..."
    w = ImageDraw.Draw(Image.new("L", (1, 1))).textlength(text, f) + f.size * 2.4
    img = Image.new("RGBA", (int(w) + 8, int(f.size * 2.1) + 8))
    label(ImageDraw.Draw(img), 4, 4, text, f)
    img = img.resize((img.width // 2, img.height // 2), Image.LANCZOS)
    return img, (sw - img.width) // 2, sh - img.height - round(70 * k)


class Overlay:
    def __init__(self):
        self.q = queue.Queue()
        self.ready = threading.Event()
        threading.Thread(target=self._run, daemon=True, name="overlay").start()
        self.ready.wait(5)

    def _call(self, *job):
        done = threading.Event()
        self.q.put((job, done))
        done.wait(3)

    def target(self, *args, **kw):
        self._call("mark", draw_target(*args, **kw))

    def pill(self, text):
        self._call("pill", draw_pill(text) if text else None)

    def clear_target(self):
        self._call("mark", None)

    def hide(self):
        self._call("hide", None)

    def show(self):
        self._call("show", None)

    def _run(self):
        self.proc = WNDPROC(lambda h, m, w, l: u.DefWindowProcW(h, m, w, l))
        cls = WNDCLASS(proc=self.proc, name="SkyDiveOverlay")
        u.RegisterClassW(C.byref(cls))
        # layered | transparent | topmost | tool window | never activates
        self.wins = {n: u.CreateWindowExW(0x080800A8, "SkyDiveOverlay", None, 0x80000000, 0, 0, 1, 1, None, None, None, None)
                     for n in ("mark", "pill")}
        self.on = {"mark": False, "pill": False}
        self.ready.set()
        msg = W.MSG()
        while True:
            while u.PeekMessageW(C.byref(msg), None, 0, 0, 1):
                u.DispatchMessageW(C.byref(msg))
            try:
                (kind, data), done = self.q.get(timeout=.05)
            except queue.Empty:
                continue
            try:
                if kind in ("hide", "show"):
                    for n, h in self.wins.items():
                        u.ShowWindow(h, 8 if kind == "show" and self.on[n] else 0)
                elif data is None:
                    self.on[kind] = False
                    u.ShowWindow(self.wins[kind], 0)
                else:
                    self._paint(self.wins[kind], data, fade=not self.on[kind])
                    self.on[kind] = True
            finally:
                done.set()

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
