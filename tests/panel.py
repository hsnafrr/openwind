# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""The real panel window: it hides, returns, and cannot be clicked by OpenWind. Also what it all costs while idle.

    python tests/panel.py
"""
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["OPENWIND_HOME"] = tempfile.mkdtemp(prefix="openwind-panel-")
from PIL import ImageGrab  # noqa: E402

from openwind import config, hands, win  # noqa: E402
from openwind.__main__ import open_panel  # noqa: E402
from openwind.app import App  # noqa: E402
from openwind.server import make_server  # noqa: E402

app, bad = App({**config.DEFAULTS, "port": 4792}), []
threading.Thread(target=make_server(app).serve_forever, daemon=True).start()
proc = open_panel(f"http://127.0.0.1:4792/?k={app.key}")


def check(name, ok, note=""):
    print(("PASS " if ok else "FAIL ") + name + (f"   {note}" if note else ""), flush=True)
    if not ok:
        bad.append(name)


for _ in range(150):
    h = app._panel_window()
    if h and app.listeners:
        break
    time.sleep(.1)
check("the panel opens and connects", bool(h) and bool(app.listeners))
time.sleep(2.5)
win.activate(h)
time.sleep(.6)
x0, y0, x1, y1 = win.rect(h)
shot = ImageGrab.grab((x0 + 12, y0 + 60, x1 - 12, y1 - 12)).convert("RGB")
shot.save(Path(os.environ["OPENWIND_HOME"]) / "panel.png")
total, colours = shot.width * shot.height, shot.getcolors(1 << 24)
near = lambda c, want: max(abs(a - b) for a, b in zip(c, want)) < 12  # noqa: E731
paper = {n: sum(k for k, c in colours if near(c, v)) / total for n, v in (("ivory", (255, 252, 242)), ("navy", (10, 17, 40)))}
gold = sum(k for k, c in colours if near(c, (212, 175, 106))) / total
check("the panel is really drawn on the screen", max(paper.values()) > .4 and min(paper.values()) > .003 and gold > .002,
      f"ivory {paper['ivory']:.0%}, navy {paper['navy']:.1%}, gold {gold:.1%}, picture in {os.environ['OPENWIND_HOME']}")
t = time.perf_counter()
app.panel(False)
gone = (time.perf_counter() - t) * 1000
check("hides and hands the keyboard over", bool(win.user32.IsIconic(h)) and win.user32.GetForegroundWindow() != h, f"{gone:.0f} ms")
time.sleep(.5)
app.panel(True)
time.sleep(.6)
check("comes back", not win.user32.IsIconic(h))
x0, y0, x1, y1 = win.rect(h)
spots = [(x, y) for x in range(x0 + 40, x1 - 30, 60) for y in range(y0 + 60, y1 - 30, 60) if app.is_panel(win.window_at(x, y)["hwnd"])]
app.guard.begin()
app.guard.hooked = False  # with the brake off OpenWind cannot touch the mouse even if the check fails
said = ""
real, app.panel = app.panel, lambda v: None  # keep it in the way
if spots:
    try:
        app.hands.run('>> click {} {} "Allow once"'.format(*win.to_view(*spots[0])))
    except (hands.Refused, Exception) as e:
        said = str(e)
check("refuses to click its own panel", "own panel" in said and app.hands.actions == 0, said or "covered by another window")
app.panel = real
app.guard.end()

name = Path(os.environ["OPENWIND_HOME"]).name
ps = ("$i=(Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\"|?{$_.CommandLine -like '*" + name + "*'}).ProcessId;"
      "$c=Get-CimInstance Win32_PerfFormattedData_PerfProc_Process|?{$i -contains $_.IDProcess};'{0:n0} MB'-f(($c|measure WorkingSetPrivate -Sum).Sum/1MB)")
time.sleep(5)
a, t = time.process_time(), time.monotonic()
time.sleep(8)
cpu = (time.process_time() - a) / (time.monotonic() - t) * 100 / os.cpu_count()
me = subprocess.run(["powershell", "-NoProfile", "-Command", f"[int]((Get-Process -Id {os.getpid()}).WorkingSet64/1MB)"], capture_output=True, text=True).stdout.strip()
edge = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.strip()
check("idle costs next to nothing", cpu < 1, f"{cpu:.2f}% CPU, OpenWind {me} MB, panel window {edge}")
subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
print("ALL PASSED" if not bad else f"{len(bad)} FAILED: {bad}", flush=True)
os._exit(bool(bad))
