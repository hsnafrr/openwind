"""Thin Win32 layer: screen capture, input, windows. No policy lives here."""
import base64
import ctypes as C
import io
import time
from ctypes import wintypes as W

from PIL import ImageGrab

user32 = C.WinDLL("user32", use_last_error=True)
gdi32 = C.WinDLL("gdi32")
kernel32 = C.WinDLL("kernel32", use_last_error=True)
MAGIC = 0x5D1FE  # stamped on every event SkyDive sends, so anything else is a human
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


def _send(item):
    if user32.SendInput(1, C.byref(item), C.sizeof(INPUT)) != 1:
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
    raw = ch.encode("utf-16-le")
    units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
    for unit in units:
        for up in (0, 2):
            _send(INPUT(1, _U(ki=KEYBDINPUT(0, unit, 4 | up, 0, MAGIC))))


VK = {"ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B,
      "enter": 0x0D, "return": 0x0D, "tab": 9, "esc": 0x1B, "escape": 0x1B, "space": 0x20,
      "backspace": 8, "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
      "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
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


def screenshot():
    img = ImageGrab.grab().convert("RGB").resize(view_size())
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=78)
    return base64.b64encode(buf.getvalue()).decode()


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


def foreground():
    return window_info(user32.GetForegroundWindow())


def window_at(x, y):
    return window_info(user32.GetAncestor(user32.WindowFromPoint(W.POINT(x, y)), 2))


def windows():
    found = []

    @EnumProc
    def cb(hwnd, _):
        if user32.IsWindowVisible(W.HWND(hwnd)) and title(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found


def show_window(hwnd, visible):
    """Minimise, or bring back on top without taking focus."""
    user32.ShowWindow(W.HWND(hwnd), 4 if visible else 7)
    if visible:
        user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0013)


def settle(seconds):
    time.sleep(seconds)
