# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""From the last spoken word to the action and to the answer, in the real panel, hands-free.

    python tests/talk.py            plain requests only, no model
    python tests/talk.py --claude   also asks the real Claude, with a made-up screen and no picture (uses a little of your plan)

Needs playwright. A Windows voice plays the person; the microphone is not used.
"""
import atexit
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["OPENWIND_HOME"] = tempfile.mkdtemp(prefix="openwind-talk-")
from playwright.sync_api import sync_playwright  # noqa: E402

from openwind import __main__ as start, config, server, win  # noqa: E402
from openwind.app import App  # noqa: E402

SAY = [("Open Calculator.", False), ("Scroll down.", False)]  # the second one is said while the first answer is still being spoken
if "--claude" in sys.argv:
    SAY += [("What is the capital of Japan?", True), ("Open Calculator and type twelve times eight.", True)]
home, bad, now = Path(os.environ["OPENWIND_HOME"]), [], time.perf_counter
script = "Add-Type -AssemblyName System.Speech;$f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono);$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
script += "".join(f"$s.SetOutputToWaveFile('{home / f'{i}.wav'}',$f);$s.Speak('{t}');" for i, (t, _) in enumerate(SAY)) + "$s.Dispose()"
subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


PORT, DEBUG = free_port(), free_port()  # never share a window with an earlier run


def sound(i):
    with wave.open(str(home / f"{i}.wav")) as w:
        pcm = w.readframes(w.getnframes())
    while pcm[-1600:] and max(abs(int.from_bytes(pcm[k:k + 2], "little", signed=True)) for k in range(len(pcm) - 1600, len(pcm), 2)) < 250:
        pcm = pcm[:-1600]  # a file ends in silence, a person's last word does not
    return pcm


class Person:
    """Stands in for the microphone: a quiet room, and speech in real time when asked."""
    speech, ended = b"", 0

    def __init__(self, _, on_block):
        self.put, self.on = on_block, False

    def start(self):
        self.on = True
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        due = now()
        while self.on:
            part, Person.speech = Person.speech[:1600], Person.speech[1600:]
            if part and not Person.speech:
                Person.ended = now()
            self.put(part.ljust(1600, b"\0"))
            due += .05
            time.sleep(max(0, due - now()))

    def stop(self):
        self.on = False


server.Mic = Person
app = App({**config.DEFAULTS, "port": PORT, "send_screen": False})
marks = {}
real_run, real_describe = app.hands.run, app.hands.describe
app.hands.run = lambda line: (marks.setdefault("act", now()), marks.setdefault("lines", []).append(line), real_run(line))[2]
app.hands.describe = lambda: real_describe() if win.foreground()["title"] == "Calculator" else 'Front window: "Demo" (demo.exe)\n#1 button "Demo button"'
real_hear = app.ear.hear


def hear(pcm, *a):
    t = now()
    out = real_hear(pcm, *a)
    marks.setdefault("wrote", []).append(round(now() - t, 2))
    return out


app.ear.hear = hear
threading.Thread(target=server.make_server(app).serve_forever, daemon=True).start()
app.get_ready()
real_popen = subprocess.Popen
start.subprocess.Popen = lambda cmd, **k: real_popen([*cmd, f"--remote-debugging-port={DEBUG}"] if "msedge" in str(cmd[0]).lower() else cmd, **k)
edge = start.open_panel(f"http://127.0.0.1:{PORT}/?k={app.key}")


def clean():
    app.guard.stop("test over")
    app.brain.kill()
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(edge.pid)], capture_output=True)


atexit.register(clean)
threading.Timer(100, lambda: (print("FAILED: took too long", flush=True), clean(), os._exit(1))).start()
with sync_playwright() as p:
    for _ in range(60):
        try:
            web = p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG}")
            break
        except Exception:
            time.sleep(.2)
    page = web.contexts[0].pages[0]
    page.wait_for_function("speechSynthesis.getVoices().length > 0")
    page.wait_for_timeout(3000)
    page.expose_function("spoke", lambda text, at: marks.setdefault("spoke", (now(), text)) if at == "start" else marks.update(problem=at))
    page.evaluate("""() => { const real = speechSynthesis.speak.bind(speechSynthesis);
        speechSynthesis.speak = u => { u.volume = 0; u.addEventListener("start", () => spoke(u.text, "start"));
          u.addEventListener("error", e => e.error !== "canceled" && e.error !== "interrupted" && spoke(u.text, e.error)); real(u); }; }""")
    page.evaluate("document.getElementById('free').click()")  # a script's click is no user gesture, as when only the voice is used
    page.wait_for_timeout(1200)
    page.evaluate("aloud = ['The capital of Japan is Tokyo.']")
    echo = page.evaluate("[isEcho('capital of Japan is Tokyo'), isEcho('open the calculator'), isEcho('stop')]")
    print("PASS" if echo == [True, False, False] else "FAIL", "tells its own voice from yours")
    bad += [] if echo == [True, False, False] else ["echo"]
    state = page.evaluate("[free, !!line_in, document.getElementById('hint')?.textContent]")
    if state[:2] != [True, True]:
        print("FAIL hands-free did not start", state)
    for i, (text, model) in enumerate(SAY):
        marks.clear()
        app.finished.wait(20)
        Person.ended, Person.speech = 0, sound(i)
        limit = now() + 25
        while now() < limit and not (Person.ended and app.task and app.finished.is_set() and "id" in app.task and marks.get("task") != app.task["id"] and (marks.get("act") or marks.get("spoke"))):
            page.wait_for_timeout(20)
        page.wait_for_timeout(900)
        after = lambda t: "-" if t is None else f"{t - Person.ended:.2f} s"  # noqa: E731
        spoke = marks.get("spoke")
        ok = bool(marks.get("act") or spoke) and "problem" not in marks and (model or i or bool(spoke))
        bad += [] if ok else [text]
        print("PASS" if ok else "FAIL", text)
        print(f"       acts after {after(marks.get('act'))}, speaks after {after(spoke and spoke[0])}: {spoke[1] if spoke else ''!r}")
        print(f"       writing took {marks.get('wrote')} s, {app.task and app.task['status']}, {marks.get('lines', [])} {marks.get('problem', '')}", flush=True)
print("ALL PASSED" if not bad else f"{len(bad)} FAILED: {bad}", flush=True)
clean()
os._exit(bool(bad))
