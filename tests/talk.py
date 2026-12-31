# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Hands-free in the real panel: acts at once, works in silence, queues new orders, speaks after 10 quiet seconds.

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

SAY = [("Open Calculator.", False), ("Scroll down.", False)]
if "--claude" in sys.argv:
    SAY += [("What is the capital of Japan?", True), ("Open Calculator and type twelve times eight.", True), ("Scroll down.", False)]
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
marks, acts, done, spoken = {}, [], [], []
real_finish = app.finish


def finish(run, *a, **k):
    real_finish(run, *a, **k)
    done.append((now(), run.text, app.task["status"]))


app.finish = finish
real_run, real_describe = app.hands.run, app.hands.describe
app.hands.run = lambda line: (acts.append((now(), line)), real_run(line))[1]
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
    page.expose_function("spoke", lambda text, at: spoken.append((now(), text)) if at == "start" else bad.append(f"voice: {at}"))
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

    def say(i):
        Person.ended, Person.speech = 0, sound(i)
        while not Person.ended:
            page.wait_for_timeout(10)
        return Person.ended

    def until(test, seconds):
        end = now() + seconds
        while now() < end and not test():
            page.wait_for_timeout(20)
        return test()

    def check(name, ok, note=""):
        print("PASS" if ok else "FAIL", name, f"  {note}", flush=True)
        bad.extend([] if ok else [name])

    def quiet_then_speaks(name, last, count):
        """Nothing is said while the user talks or OpenWind works; one line comes after ten quiet seconds."""
        until(lambda: len(done) >= count, 25)
        until(lambda: spoken, 14)
        page.wait_for_timeout(700)
        from_last = [round(t - last, 1) for t, _ in spoken]
        check(name, len(spoken) == 1 and from_last[0] >= 9.8 and spoken[0][0] >= done[-1][0] and spoken[0][0] - max(last, done[-1][0]) < 11.5, f"{from_last} s after the last word: {[x for _, x in spoken]}")

    first = say(0)
    check("acts at once", until(lambda: acts, 5), acts and f"{acts[0][0] - first:.2f} s, {acts[0][1]}")
    page.wait_for_timeout(1500)
    last = say(1)
    until(lambda: len(acts) > 1, 5)
    check("and again", len(acts) > 1, len(acts) > 1 and f"{acts[1][0] - last:.2f} s, {acts[1][1]}")
    quiet_then_speaks("does not interrupt, speaks after 10 quiet seconds", last, 2)
    if len(SAY) > 2:
        page.wait_for_timeout(1500)
        for box in (acts, done, spoken):
            box.clear()
        last = say(2)
        check("answers a question right away", until(lambda: spoken, 9), f"{spoken and (round(spoken[0][0] - last, 2), spoken[0][1])} {[x[1:] for x in done]} {[x[1] for x in acts]} heard {marks.get('wrote')} " + str(page.evaluate("[held, worked, !!take, sentence]")))
        page.wait_for_timeout(3500)
        for box in (acts, done, spoken):
            box.clear()
        say(3)
        until(lambda: app.guard.busy, 5)
        last = say(4)  # a second order while the first is running
        quiet_then_speaks("two orders: works in silence, then speaks once", last, 2)
        check("did both, in order", [x[2] for x in done] == ["COMPLETED", "COMPLETED"] and "alculator" in done[0][1] and "croll" in done[1][1], f"{done and [x[1:] for x in done]} {[x[1] for x in acts]}")
print("ALL PASSED" if not bad else f"{len(bad)} FAILED: {bad}", flush=True)
clean()
os._exit(bool(bad))
