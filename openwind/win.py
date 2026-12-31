# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Thin Win32 layer: screen capture, input, windows. No policy lives here."""
import base64
import ctypes as C
import io
import time
from ctypes import wintypes as W

from PIL import Image, ImageChops, ImageDraw

user32 = C.WinDLL("user32", use_last_error=True)
gdi32 = C.WinDLL("gdi32")
kernel32 = C.WinDLL("kernel32", use_last_error=True)
MAGIC = 0x5D1FE  # stamped on every event OpenWind sends, so anything else is a human
ULONG_PTR = C.c_size_t

try:
    user32.SetProcessDpiAwarenessContext.argtypes = [C.c_void_p]
    user32.SetProcessDpiAwarenessContext(C.c_void_p(-4))
except AttributeError:
    user32.SetProcessDPIAware()


class MOUSEINPUT(C.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD),
                ("dwFlags", W.DWORD), ("time", W.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(C.Structure):
    _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD),
                ("time", W.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _U(C.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(C.Structure):
    _fields_ = [("type", W.DWORD), ("u", _U)]


user32.SendInput.argtypes = [W.UINT, C.POINTER(INPUT), C.c_int]
user32.WindowFromPoint.argtypes = [W.POINT]
user32.WindowFromPoint.restype = W.HWND
user32.GetAncestor.argtypes = [W.HWND, W.UINT]
user32.GetAncestor.restype = W.HWND
user32.GetForegroundWindow.restype = W.HWND
user32.SetWindowPos.argtypes = [W.HWND, W.HWND, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT]
user32.VkKeyScanW.argtypes = [W.WCHAR]
user32.VkKeyScanW.restype = C.c_short
kernel32.OpenProcess.restype = W.HANDLE
kernel32.CloseHandle.argtypes = [W.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD)]
EnumProc = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)


def _send(*items):
    if user32.SendInput(len(items), (INPUT * len(items))(*items), C.sizeof(INPUT)) != len(items):
        raise OSError("Windows refused the input. The window may be running as administrator.")


def mouse_event(flags, data=0, x=0, y=0, magic=MAGIC):
    _send(INPUT(0, _U(mi=MOUSEINPUT(x, y, data & 0xFFFFFFFF, flags, 0, magic))))


def move(x, y, magic=MAGIC):
    w, h = screen_size()
    mouse_event(0x8001, 0, round(x * 65535 / (w - 1)), round(y * 65535 / (h - 1)), magic)


BUTTONS = {"left": (2, 4), "right": (8, 16), "middle": (32, 64)}


def wheel(amount, horizontal=False):
    mouse_event(0x1000 if horizontal else 0x0800, amount * 120)


def key_event(vk, up=False, magic=MAGIC):
    ext = 1 if vk in (0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B) else 0
    _send(INPUT(1, _U(ki=KEYBDINPUT(vk, user32.MapVirtualKeyW(vk, 0), ext | (2 if up else 0), 0, magic))))


def char_event(ch):
    """One character as the real key that makes it, or as Unicode when no plain key does.

    Windows 11 Notepad reads fast Unicode input too late and repeats letters; real keys are safe.
    Returns False for Unicode, so the caller can leave it more time.
    """
    scan = user32.VkKeyScanW(ch) if len(ch.encode("utf-16-le")) == 2 else -1
    if scan != -1 and scan >> 8 in (0, 1) and not user32.GetKeyState(0x14) & 1:
        vk, shift = scan & 0xFF, scan >> 8
        code = user32.MapVirtualKeyW(vk, 0)
        keys = [(vk, code, 0), (vk, code, 2)]
        if shift:
            keys = [(0x10, 0x2A, 0), *keys, (0x10, 0x2A, 2)]
        _send(*(INPUT(1, _U(ki=KEYBDINPUT(*k, 0, MAGIC))) for k in keys))
        return True
    raw = ch.encode("utf-16-le")
    units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
    _send(*(INPUT(1, _U(ki=KEYBDINPUT(0, unit, 4 | up, 0, MAGIC))) for unit in units for up in (0, 2)))
    return False


VK = {"ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B,
      "enter": 0x0D, "return": 0x0D, "tab": 9, "esc": 0x1B, "escape": 0x1B, "space": 0x20,
      "backspace": 8, "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
      "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
      "volumeup": 0xAF, "volumedown": 0xAE, "mute": 0xAD, "playpause": 0xB3, "nexttrack": 0xB0, "prevtrack": 0xB1,
      **{f"f{i}": 0x6F + i for i in range(1, 13)}}


def parse_keys(combo):
    """'ctrl+shift+s' -> virtual key codes."""
    parts = [p.strip().lower() for p in combo.replace("++", "+plus").split("+") if p.strip()]
    codes = []
    for p in parts:
        p = "+" if p == "plus" else p
        if p in VK:
            codes.append(VK[p])
        elif len(p) == 1 and user32.VkKeyScanW(p) != -1:
            codes.append(user32.VkKeyScanW(p) & 0xFF)
        else:
            raise ValueError(f"Unknown key: {p}")
    if not codes:
        raise ValueError("No key given")
    return codes


kernel32.GlobalAlloc.argtypes, kernel32.GlobalAlloc.restype = [W.UINT, C.c_size_t], C.c_void_p
kernel32.GlobalLock.argtypes, kernel32.GlobalLock.restype = [C.c_void_p], C.c_void_p
kernel32.GlobalUnlock.argtypes = kernel32.GlobalFree.argtypes = [C.c_void_p]
kernel32.GlobalSize.argtypes, kernel32.GlobalSize.restype = [C.c_void_p], C.c_size_t
user32.GetClipboardData.restype = C.c_void_p
user32.SetClipboardData.argtypes, user32.SetClipboardData.restype = [W.UINT, C.c_void_p], C.c_void_p
user32.OpenClipboard.argtypes = [W.HWND]
UNREADABLE = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E}  # handles that are not plain memory


def _open_clipboard():
    for _ in range(20):
        if user32.OpenClipboard(None):
            return
        time.sleep(.01)
    raise OSError("Another program is using the clipboard")


def clipboard_read(limit=30_000_000):
    """Everything on the clipboard as [(format, bytes)], or None if it could not be put back exactly."""
    _open_clipboard()
    try:
        out, fmt, total = [], 0, 0
        while fmt := user32.EnumClipboardFormats(fmt):
            if fmt in UNREADABLE:
                if fmt == 2 and user32.IsClipboardFormatAvailable(8):
                    continue  # Windows rebuilds the bitmap from the DIB
                return None
            h = user32.GetClipboardData(fmt)
            size = kernel32.GlobalSize(h) if h else 0
            total += size
            if not size or total > limit:
                return None
            out.append((fmt, C.string_at(kernel32.GlobalLock(h), size)))
            kernel32.GlobalUnlock(h)
        return out
    finally:
        user32.CloseClipboard()


def clipboard_write(items, private=False):
    """private: ask Windows to keep it out of the clipboard history and the cloud."""
    if private:
        items = [*items, *((user32.RegisterClipboardFormatW(n), bytes(4)) for n in
                           ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard"))]
    _open_clipboard()
    try:
        user32.EmptyClipboard()
        for fmt, data in items:
            h = kernel32.GlobalAlloc(2, len(data))
            C.memmove(kernel32.GlobalLock(h), data, len(data))
            kernel32.GlobalUnlock(h)
            if not user32.SetClipboardData(fmt, h):
                kernel32.GlobalFree(h)
    finally:
        user32.CloseClipboard()


user32.SendMessageTimeoutW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM, W.UINT, W.UINT, C.c_void_p]


def ready(hwnd, ms=400):
    """Waits until the window answers, so keys are not poured into an app that is busy drawing."""
    user32.SendMessageTimeoutW(W.HWND(hwnd), 0, 0, 0, 2, ms, None)


def cursor():
    p = W.POINT()
    user32.GetCursorPos(C.byref(p))
    return p.x, p.y


def screen_size():
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def view_size(max_w=1280):
    """Size of the picture the model sees. Its coordinates are in this space."""
    w, h = screen_size()
    s = min(1, max_w / w)
    return round(w * s), round(h * s)


def to_screen(x, y):
    (w, h), (vw, vh) = screen_size(), view_size()
    if not (0 <= x < vw and 0 <= y < vh):
        raise ValueError(f"({x}, {y}) is outside the {vw}x{vh} screenshot")
    return min(w - 1, round(x * w / vw)), min(h - 1, round(y * h / vh))


def to_view(x, y):
    (w, h), (vw, vh) = screen_size(), view_size()
    return round(x * vw / w), round(y * vh / h)


class BMI(C.Structure):
    _fields_ = [("size", W.DWORD), ("w", W.LONG), ("h", W.LONG), ("planes", W.WORD), ("bits", W.WORD),
                ("comp", W.DWORD), ("img", W.DWORD), ("x", W.LONG), ("y", W.LONG), ("used", W.DWORD), ("imp", W.DWORD)]


user32.GetDC.argtypes, user32.GetDC.restype = [W.HWND], W.HDC
user32.ReleaseDC.argtypes = [W.HWND, W.HDC]
gdi32.CreateCompatibleDC.argtypes, gdi32.CreateCompatibleDC.restype = [W.HDC], W.HDC
gdi32.SelectObject.argtypes, gdi32.SelectObject.restype = [W.HDC, C.c_void_p], C.c_void_p
gdi32.DeleteObject.argtypes, gdi32.DeleteDC.argtypes = [C.c_void_p], [W.HDC]
gdi32.CreateDIBSection.restype = C.c_void_p
gdi32.CreateDIBSection.argtypes = [W.HDC, C.c_void_p, W.UINT, C.POINTER(C.c_void_p), W.HANDLE, W.DWORD]
gdi32.SetStretchBltMode.argtypes = [W.HDC, C.c_int]
gdi32.StretchBlt.argtypes = [W.HDC] + [C.c_int] * 4 + [W.HDC] + [C.c_int] * 4 + [W.DWORD]


def grab(w, h, smooth=True):
    """The main screen scaled to w x h by Windows itself, which is far cheaper than scaling it here."""
    screen = user32.GetDC(None)
    dc, bits = gdi32.CreateCompatibleDC(screen), C.c_void_p()
    info = BMI(C.sizeof(BMI), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    bmp = gdi32.CreateDIBSection(dc, C.byref(info), 0, C.byref(bits), None, 0)
    old = gdi32.SelectObject(dc, bmp)
    try:
        gdi32.SetStretchBltMode(dc, 4 if smooth else 3)
        if not gdi32.StretchBlt(dc, 0, 0, w, h, screen, 0, 0, *screen_size(), 0x00CC0020):
            raise OSError("Windows did not let OpenWind see the screen. It may be locked.")
        return Image.frombuffer("RGB", (w, h), C.string_at(bits, w * h * 4), "raw", "BGRX", 0, 1)
    finally:
        gdi32.SelectObject(dc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(dc)
        user32.ReleaseDC(None, screen)


VAULTS = {"1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe", "dashlane.exe", "lastpass.exe", "proton pass.exe",
          "protonpass.exe", "credentialuibroker.exe"}


def screenshot():
    """JPEG for the model. Password manager windows are painted over before anything leaves this function."""
    img = grab(*view_size())
    for hwnd in windows():
        if process_name(hwnd) in VAULTS:
            x0, y0, x1, y1 = rect(hwnd)
            if x1 > x0 and y1 > y0 and not user32.IsIconic(W.HWND(hwnd)):
                ImageDraw.Draw(img).rectangle((*to_view(x0, y0), *to_view(x1, y1)), fill=(20, 20, 20))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=76)
    return base64.b64encode(buf.getvalue()).decode()


def thumb():
    return grab(96, 60, False).convert("L")


def differs(a, b):
    """Share of the screen that changed between two thumbs, 0 to 1."""
    return sum(ImageChops.difference(a, b).point(lambda v: v > 12, "1").histogram()[1:]) / (a.width * a.height)


def title(hwnd):
    buf = C.create_unicode_buffer(512)
    user32.GetWindowTextW(W.HWND(hwnd), buf, 512)
    return buf.value


def process_name(hwnd):
    pid = W.DWORD()
    user32.GetWindowThreadProcessId(W.HWND(hwnd), C.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid)
    if not h:
        return ""
    buf, size = C.create_unicode_buffer(512), W.DWORD(512)
    kernel32.QueryFullProcessImageNameW(h, 0, buf, C.byref(size))
    kernel32.CloseHandle(h)
    return buf.value.rsplit("\\", 1)[-1].lower()


def window_info(hwnd):
    return {"hwnd": hwnd or 0, "title": title(hwnd) if hwnd else "", "process": process_name(hwnd) if hwnd else ""}


def rect(hwnd):
    r = W.RECT()
    user32.GetWindowRect(W.HWND(hwnd), C.byref(r))
    return r.left, r.top, r.right, r.bottom


def pid_of(hwnd):
    pid = W.DWORD()
    user32.GetWindowThreadProcessId(W.HWND(hwnd), C.byref(pid))
    return pid.value


def foreground():
    return window_info(user32.GetForegroundWindow())


def window_at(x, y):
    return window_info(user32.GetAncestor(user32.WindowFromPoint(W.POINT(x, y)), 2))


def _cloaked(hwnd):
    v = W.DWORD()
    C.windll.dwmapi.DwmGetWindowAttribute(W.HWND(hwnd), 14, C.byref(v), 4)
    return bool(v.value)


def windows(titled=True):
    """Visible top-level windows, topmost first."""
    found = []

    @EnumProc
    def cb(hwnd, _):
        if user32.IsWindowVisible(W.HWND(hwnd)) and (not titled or title(hwnd)) and not _cloaked(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found


def popups(hwnd):
    """Menus and dropdowns are windows of their own, above the one that opened them."""
    out, pid = [], pid_of(hwnd)
    for h in windows(False):
        if h == hwnd:
            break
        x0, y0, x1, y1 = rect(h)
        if pid_of(h) == pid and x1 - x0 > 20 and y1 - y0 > 20 and not user32.IsIconic(W.HWND(h)):
            out.append(h)
    return out[:2]


def activate(hwnd):
    """Bring a window to the front. The unassigned key makes Windows accept the request."""
    key_event(0xE8, True)
    user32.ShowWindow(W.HWND(hwnd), 9 if user32.IsIconic(W.HWND(hwnd)) else 5)
    return bool(user32.SetForegroundWindow(W.HWND(hwnd)))


def show_window(hwnd, visible):
    """Minimise (handing the keyboard to the next window), or bring back on top without taking focus."""
    user32.ShowWindow(W.HWND(hwnd), 4 if visible else 6 if user32.GetForegroundWindow() == hwnd else 7)
    if visible:
        user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0013)
