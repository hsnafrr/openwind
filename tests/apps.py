# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Real Windows apps, no model: opens Calculator, and with --notepad types into a temporary file in Notepad.

    python tests/apps.py [--notepad]     (hands off the mouse for about 20 seconds)

Notepad reopens the tabs of its last session when it starts, which is why it is not touched unless you ask.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = Path(tempfile.mkdtemp(prefix="openwind-apps-"))
os.environ["OPENWIND_HOME"] = str(TMP)
from openwind import config, win  # noqa: E402
from openwind.app import App  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
app = App({**config.DEFAULTS, "port": 4794})
bus, bad = app.listen(), []


def check(name, ok, note=""):
    print(("PASS " if ok else "FAIL ") + name + (f"   {note}" if note else ""), flush=True)
    if not ok:
        bad.append(name)


def ask(text):
    while not bus.empty():
        bus.get()
    t = time.perf_counter()
    app.send(text, False)
    while True:
        e = bus.get(timeout=30)
        if e["kind"] == "pending" and e["data"]:
            app.answer(e["data"]["id"], False)
        if e["kind"] == "done":
            return e["data"], round((time.perf_counter() - t) * 1000)


def close(hwnd):
    win.user32.PostMessageW(win.W.HWND(hwnd), 0x10, 0, 0)



def mine(line):
    """Runs a line only while the temporary page is in front, never in a file of the user's."""
    assert "openwind-test-page" in win.foreground()["title"], "the temporary page is not in front"
    return app.hands.run(line)


try:
    end = time.time() + 30
    while not app.hands.apps and time.time() < end:
        time.sleep(.2)
    check("knows the installed apps", len(app.hands.apps) > 20, f"{len(app.hands.apps)} apps")
    before = set(win.windows())
    r, ms = ask("Open Calculator")
    new = [h for h in win.windows() if h not in before]
    check("opens Calculator without a model", r["status"] == "COMPLETED" and win.title(win.user32.GetForegroundWindow()) in ("Calculator", "Kalkulator"), f"{ms} ms, {r['report']}")
    time.sleep(1)
    r, ms = ask("press 7")
    check("a key reaches the app", r["status"] == "COMPLETED", f"{ms} ms")
    time.sleep(.3)
    shown = [e["name"] for e in app.hands.read()]
    check("Calculator shows 7", any(n.lower().endswith(" 7") for n in shown), [n for n in shown if "isplay" in n or "ampil" in n])
    for h in new:
        close(h)
    time.sleep(.6)

    if "--notepad" not in sys.argv:
        raise SystemExit
    page = TMP / "openwind-test-page.txt"
    page.write_text("", "utf-8")
    subprocess.Popen(["notepad.exe", str(page)])
    note = None
    for _ in range(100):
        note = next((h for h in win.windows() if "openwind-test-page" in win.title(h)), None)
        if note:
            break
        time.sleep(.1)
    time.sleep(1)
    win.activate(note)
    time.sleep(.5)
    assert "openwind-test-page" in win.foreground()["title"], "the temporary page is not in front, so nothing is typed"
    words = "The quick brown fox jumps over 13 lazy dogs; bookkeeper, aardvark, llama! é 😀 Nasi goreng telur mata sapi. "
    text = (words * 6).strip()
    app.guard.begin()
    app.hands.reset()
    marker = [(13, "isi clipboard milikku\0".encode("utf-16-le"))]
    user_had = win.clipboard_read()
    if user_had is not None:
        win.clipboard_write(marker)
    for name, want, limit in (("pastes long text", text, None), ("types short text key by key", words.replace("😀 ", "").strip(), 10 ** 6)):
        app.hands.PASTE_FROM = limit or 4
        t = time.perf_counter()
        mine(f">> type {json.dumps(want)}")
        took = time.perf_counter() - t
        mine(">> press ctrl+s")
        time.sleep(.8)
        got = page.read_text("utf-8-sig")
        check(name + " exactly", got == want, f"{len(want)} characters in {took:.1f} s" + ("" if got == want else f": {got[:160]!r}"))
        mine(">> press ctrl+a")
        mine(">> press backspace")
    if user_had is not None:
        check("the clipboard is given back", dict(win.clipboard_read()).get(13, b"").startswith(marker[0][1][:-2]))
        win.clipboard_write(user_had)
    mine(">> press ctrl+s")
    mine(">> press ctrl+w")
    app.guard.end()
except SystemExit:
    pass
finally:
    app.guard.end()
print("ALL PASSED" if not bad else f"{len(bad)} FAILED: {bad}", flush=True)
os._exit(bool(bad))
