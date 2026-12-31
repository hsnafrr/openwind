# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Live test on the real desktop: real Claude Code, real mouse, scripted model.

    python tests/live.py            (keep your hands off the mouse for about a minute)
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="openwind-live-"))
os.environ["OPENWIND_HOME"] = str(TMP)
from openwind import config, win  # noqa: E402
from openwind.app import App  # noqa: E402
from openwind.server import make_server  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
SCRIPT, SEEN, PACE = [], [], [.004]


class Model(BaseHTTPRequestHandler):
    """Speaks just enough of the Messages API to play a scripted Claude."""
    def log_message(self, *_): pass
    def do_HEAD(self): self.send_response(200); self.end_headers()
    def do_GET(self): self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers()

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "count_tokens" in self.path:
            out = b'{"input_tokens": 10}'
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)
            return
        last = next(m["content"] for m in reversed(req["messages"]) if m["role"] == "user")
        parts = [{"type": "text", "text": last}] if isinstance(last, str) else last
        text = " ".join(json.dumps(b.get("content")) if b["type"] == "tool_result" else b.get("text", "") for b in parts)
        if req.get("tools"):
            SEEN.append({"model": req["model"], "text": text, "images": json.dumps(req["messages"]).count('"image/jpeg"')})
        step = SCRIPT.pop(0) if SCRIPT and req.get("tools") else "ok"
        step = step(text) if callable(step) else step
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Connection", "close"); self.end_headers()
        self.close_connection = True

        def ev(kind, **d):
            self.wfile.write(f"event: {kind}\ndata: {json.dumps({'type': kind, **d})}\n\n".encode())
        try:
            ev("message_start", message={"id": f"msg_{time.time_ns()}", "type": "message", "role": "assistant", "model": req["model"], "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})
            if isinstance(step, str):
                ev("content_block_start", index=0, content_block={"type": "text", "text": ""})
                for i in range(0, len(step), 9):  # in crumbs, as a real model does
                    ev("content_block_delta", index=0, delta={"type": "text_delta", "text": step[i:i + 9]})
                    self.wfile.flush(); time.sleep(PACE[0])
            else:
                name, args = step
                name = name if name[0].isupper() else "mcp__openwind__" + name
                ev("content_block_start", index=0, content_block={"type": "tool_use", "id": f"toolu_{time.time_ns()}", "name": name, "input": {}})
                ev("content_block_delta", index=0, delta={"type": "input_json_delta", "partial_json": json.dumps(args)})
            ev("content_block_stop", index=0)
            ev("message_delta", delta={"stop_reason": "end_turn" if isinstance(step, str) else "tool_use", "stop_sequence": None}, usage={"output_tokens": 5})
            ev("message_stop")
        except OSError:
            pass


model = ThreadingHTTPServer(("127.0.0.1", 0), Model)
threading.Thread(target=model.serve_forever, daemon=True).start()
cfg = {**config.DEFAULTS, "port": 4790, "preview_ms": 350}
app = App(cfg, {"ANTHROPIC_BASE_URL": f"http://127.0.0.1:{model.server_port}", "ANTHROPIC_API_KEY": "test-only", "CLAUDE_CONFIG_DIR": str(TMP / "claude"),
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"})
server = make_server(app)
threading.Thread(target=server.serve_forever, daemon=True).start()
bus = app.listen()
target_log = TMP / "target.txt"
exe = TMP / "openwind_target.exe"
subprocess.run([r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe", "/nologo", "/target:winexe", f"/out:{exe}", "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", str(ROOT / "tests/target.cs")], check=True, stdout=subprocess.DEVNULL)
target = subprocess.Popen([str(exe), str(target_log)])
happened = lambda: target_log.read_text('utf-8') if target_log.exists() else ""
where, bad = {}, []


def check(name, ok, note=""):
    print(("PASS " if ok else "FAIL ") + name + (f"   {note}" if note and not ok else ""), flush=True)
    if not ok: bad.append(name)


def until(fn, limit=15):
    end = time.time() + limit
    while time.time() < end:
        if fn(): return True
        time.sleep(.02)
    return False


def play(steps, answer=None, during=None, text="test", limit=45, screen=False):
    """Runs one request and returns its final event. answer replies to approvals, during runs on each status."""
    SCRIPT[:] = steps; SEEN.clear()
    while not bus.empty(): bus.get()
    app.send(text, screen=screen)
    end = time.time() + limit
    while time.time() < end:
        try: e = bus.get(timeout=.5)
        except Exception: continue
        if e["kind"] == "pending" and e["data"]:  # an unexpected question is refused, so nothing waits forever
            asked.append(e["data"]); app.answer(e["data"]["id"], bool(answer))
        if during: during(e)
        if e["kind"] == "done": return e["data"]
    app.guard.stop("test timeout"); return {"status": "TIMEOUT", "text": ""}


def n(name):
    """Fills in the # number a real model would read from the list."""
    def fill(text):
        out = name
        for want in re.findall(r"\{(\w+)\}", name):
            hit = re.search(rf'#(\d+) [\w ]+ "{want}"', text)
            out = out.replace("{%s}" % want, "#" + (hit.group(1) if hit else "999"))
        return out
    return fill


def front():
    win.activate(hwnd); time.sleep(.25)


DONE = '>> done "The note shows the text and the button reacted"\nSelesai.'
asked = []
try:
    assert until(lambda: "ready" in happened(), 25), "target window did not open"
    hwnd = next(h for h in win.windows() if win.title(h) == "OpenWind test target")
    time.sleep(.6); front()
    check("emergency brake is active", app.guard.hooked)
    app.guard.begin(); table = app.hands.describe(); app.guard.end()
    check("lists the controls of the front window", all(f'"{x}"' in table for x in ("Notes", "Password", "Bold", "Send")), table)
    app.brain.warm(); time.sleep(2)

    shots = []
    def snap(e):
        if e["kind"] == "status" and "Click Bold" in e["data"]["text"] and not shots:
            shots.append(1)
            def go(): time.sleep(.42); win.grab(*win.screen_size()).save(TMP / "highlight.png")
            threading.Thread(target=go).start()
    r = play([n('>> plan "Write a note" "Press Bold"\n>> type {Notes} "halo dunia é😀"\n>> click "Bold"\n'), DONE], during=snap, screen=True)
    check("two steps in one reply, then done", r["status"] == "COMPLETED" and len(SEEN) == 2, (r, len(SEEN)))
    check("typed the exact text", "text=halo dunia é😀\n" in happened(), happened()[-300:])
    check("clicked the safe button without asking", "clicked=Bold" in happened() and not asked, asked)
    check("uses Sonnet and shows it the result", "sonnet" in SEEN[0]["model"] and "What happened" in SEEN[1]["text"] and SEEN[1]["images"] >= 1, SEEN[-1:])

    # Speed: the first command must run while the rest is still being written.
    PACE[0] = .12; marks = {}
    def clock(e):
        if e["kind"] == "step": marks.setdefault("step", time.time())
        if e["kind"] == "delta" and "akhir" in e["data"]: marks.setdefault("text", time.time())
    front(); r = play([n('>> click {Bold}\nIni kalimat yang panjang sekali supaya terlihat bahwa perintah tidak menunggu sampai akhir kalimat ini selesai ditulis, benar-benar akhir.'), DONE], during=clock)
    PACE[0] = .004
    check("acts while the reply is still streaming", marks.get("step", 9e9) < marks.get("text", 0), marks)

    front(); r = play([n('>> click {Bold}\n>> done "I am sure it worked fine"\n'), "Oke."])
    check("done does not count before the result was seen", r["status"] == "UNVERIFIED" and "Not counted yet" in SEEN[1]["text"], (r, SEEN[1]["text"][:200]))
    front(); r = play([n('>> click {Nothing}\n>> click {Bait}\n'), "Maaf."])
    check("after a failed line the rest is skipped", "clicked=Bait" not in happened() and "NOT DONE" in SEEN[1]["text"], SEEN[1]["text"][:200])

    asked.clear(); front(); r = play([n(">> click {Send}\n"), "ok"], answer=False)
    check("Send asks first, and No means no", len(asked) == 1 and "clicked=Send" not in happened(), asked)
    asked.clear(); front(); r = play([n(">> click {Send}\n"), "done"], answer=True)
    check("Send works after Allow", "clicked=Send" in happened(), r)
    check("acting without proof is reported as not verified", r["status"] == "UNVERIFIED", r)

    front(); r = play([n('>> type {Password} "abc"\n'), "ok"])
    check("never types into a password field", "password typed" not in happened() and "password field" in SEEN[-1]["text"], SEEN[-1]["text"][:200])
    front(); r = play([n('>> fill {Notes} "baru"\n'), DONE])
    check("fill replaces the old text", happened().rsplit("text=", 1)[-1].startswith("baru\n") and "é😀b" not in happened(), happened()[-200:])

    asked.clear(); r = play([("Bash", {"command": "echo hi > made.txt"}), "ok"], answer=False)
    check("shell commands ask, with the exact command", asked and "echo hi > made.txt" in asked[0]["text"] and not (app.workdir / "made.txt").exists(), asked)
    asked.clear(); r = play([("Bash", {"command": "echo hi > made.txt"}), "ok"], answer=True)
    check("shell command runs after Allow", (app.workdir / "made.txt").exists(), SEEN[-1])

    # No model at all.
    front(); before = len(SEEN); took = []
    for word in ("select all", "copy", "scroll down"):
        t = time.perf_counter(); r = play([], text=word); took.append(round((time.perf_counter() - t) * 1000))
        check(f"instant: {word}", r["status"] == "COMPLETED" and r["quick"] and not SEEN, r)
    print("     instant commands, ms from request to finished:", took)

    app.cfg["mode"] = "guide"; front(); count = happened().count("clicked=")
    r = play([n('Tekan ini.\n>> point {Bold} "Tekan di sini"\n>> click {Bold}\n'), "Itu tombolnya."])
    check("Show me points but never clicks", happened().count("clicked=") == count and "only points" in SEEN[1]["text"] and "Mode: show me" in SEEN[0]["text"], SEEN[-1])
    app.cfg["mode"] = "act"

    # A real, unstamped input event is what a human hand looks like to Windows.
    took = []; app.cfg["preview_ms"] = 900
    def grabbed(e):
        if e["kind"] == "status" and "Click Bait" in e["data"]["text"] and not took:
            took.append(0); until(lambda: app.guard.armed, 5); time.sleep(.2)
            t = time.perf_counter(); x, y = win.cursor(); win.move(x - 60, y - 40, magic=0)
            app.guard.stopped.wait(2); took[0] = (time.perf_counter() - t) * 1000
    front(); r = play([n(">> click {Bait}\n"), "ok"], during=grabbed)
    time.sleep(.6)
    check("touching the mouse stops it before the click", r["status"] == "CANCELLED" and "clicked=Bait" not in happened(), r)
    print(f"     stop reaction: {took[0]:.1f} ms" if took else "     no stop")
    app.cfg["preview_ms"] = 350

    took.clear(); app.hands.PASTE_FROM = 10 ** 6  # key by key, so there is a middle to stop in
    def esc(e):
        if e["kind"] == "status" and e["data"]["text"].startswith("Type") and not took:
            took.append(1); until(lambda: app.hands.actions >= 2, 8); time.sleep(.25); win.key_event(0x1B, magic=0); win.key_event(0x1B, True, magic=0)
    front(); r = play([n('>> type {Notes} "' + "z" * 900 + '"\n'), "ok"], during=esc)
    time.sleep(.4); typed = happened().rsplit("text=", 1)[-1].count("z")
    check("Esc stops it in the middle of typing", r["status"] == "CANCELLED" and 0 < typed < 800, (r, typed))
    r = play(["Halo lagi."])
    check("works again right after a stop", r["status"] == "ANSWERED" and r["text"] == "Halo lagi.", r)

    # The web door.
    def hit(method, path, body=None, **h):
        c = http.client.HTTPConnection("127.0.0.1", 4790, timeout=10); c.request(method, path, body, {k.replace("_", "-"): v for k, v in h.items()}); x = c.getresponse(); d = x.read(); return x.status, x.headers, d
    ok = {"Cookie": f"openwind={app.cookie}", "Origin": "http://127.0.0.1:4790"}
    check("no cookie, no access", hit("GET", "/api/state")[0] == 403 and hit("POST", "/api/stop", "{}")[0] == 403 and hit("POST", "/api/mic", '{"on":true}')[0] == 403)
    check("other websites are refused", hit("POST", "/api/stop", "{}", Cookie=ok["Cookie"], Origin="https://evil.example")[0] == 403 and hit("GET", "/api/state", Host="evil.example", Cookie=ok["Cookie"])[0] == 403)
    check("the model's key cannot press Allow", hit("POST", "/api/answer", "{}", Authorization=f"Bearer {app.mcp_token}")[0] == 403 and hit("POST", "/mcp", "{}")[0] == 401)
    check("no path escape", hit("GET", "/../config.py", Cookie=ok["Cookie"])[0] == 404 and hit("GET", "/%2e%2e/app.py", Cookie=ok["Cookie"])[0] == 404)
    s = hit("GET", f"/?k={app.key}"); check("shortcut key signs in", s[0] == 303 and "HttpOnly" in s[1]["Set-Cookie"])
    check("panel loads with a strict policy", b"OpenWind panel" in hit("GET", "/", **ok)[2] and "script-src 'self'" in hit("GET", "/", **ok)[1]["Content-Security-Policy"])
    check("nothing acts without a running task", app.tools.call("recall", {"query": "x"})["isError"])
finally:
    app.brain.kill(); target.kill()
    print("files:", TMP)
print("ALL PASSED" if not bad else f"{len(bad)} FAILED: {bad}")
sys.stdout.flush()
os._exit(bool(bad))
