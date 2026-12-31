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
TMP = Path(tempfile.mkdtemp(prefix="skydive-live-"))
os.environ["SKYDIVE_HOME"] = str(TMP)
from skydive import config, win  # noqa: E402
from skydive.app import App  # noqa: E402
from skydive.server import make_server  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
SCRIPT, SEEN = [], []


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
        results = [b for m in req["messages"] if isinstance(m["content"], list) for b in m["content"] if b["type"] == "tool_result"]
        last = results[-1]["content"] if results else ""
        text = last if isinstance(last, str) else " ".join(b.get("text", "[image]") for b in last)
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
                ev("content_block_delta", index=0, delta={"type": "text_delta", "text": step})
            else:
                name, args = step
                name = name if name[0].isupper() else "mcp__skydive__" + name
                ev("content_block_start", index=0, content_block={"type": "tool_use", "id": f"toolu_{time.time_ns()}", "name": name, "input": {}})
                ev("content_block_delta", index=0, delta={"type": "input_json_delta", "partial_json": json.dumps(args)})
            ev("content_block_stop", index=0)
            ev("message_delta", delta={"stop_reason": "end_turn" if isinstance(step, str) else "tool_use", "stop_sequence": None}, usage={"output_tokens": 5})
            ev("message_stop")
        except OSError:
            pass


model = ThreadingHTTPServer(("127.0.0.1", 0), Model)
threading.Thread(target=model.serve_forever, daemon=True).start()
cfg = {**config.DEFAULTS, "port": 4790, "preview_ms": 700}
app = App(cfg, {"ANTHROPIC_BASE_URL": f"http://127.0.0.1:{model.server_port}", "ANTHROPIC_API_KEY": "test-only", "CLAUDE_CONFIG_DIR": str(TMP / "claude"),
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"})
server = make_server(app)
threading.Thread(target=server.serve_forever, daemon=True).start()
bus = app.listen()
target_log = TMP / "target.txt"
exe = TMP / "skydive_target.exe"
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


def play(steps, answer=None, during=None, text="test", limit=45):
    """Runs one request and returns its final event. answer replies to approvals, during runs on each status."""
    SCRIPT[:] = steps; SEEN.clear()
    while not bus.empty(): bus.get()
    app.send(text, screen=False)
    end = time.time() + limit
    while time.time() < end:
        try: e = bus.get(timeout=.5)
        except Exception: continue
        if e["kind"] == "pending" and e["data"]:  # an unexpected question is refused, so nothing waits forever
            asked.append(e["data"]); app.answer(e["data"]["id"], bool(answer))
        if during: during(e)
        if e["kind"] == "done": return e["data"]
    app.guard.stop("test timeout"); return {"status": "TIMEOUT", "text": ""}


def at(name, **kw): return lambda _: ("click", {"x": where[name][0], "y": where[name][1], "target": name, **kw})
def find(text):
    for n, x, y in re.findall(r'"([^"]*)" at \((\d+), (\d+)\)', text): where[n] = (int(x), int(y))


asked = []
try:
    assert until(lambda: "ready" in happened(), 25), "target window did not open"
    hwnd = next(h for h in win.windows() if win.title(h) == "SkyDive test target")
    time.sleep(1)
    check("emergency brake is active", app.guard.hooked)
    items = app.uia.elements(hwnd) or []
    find("\n".join(items))
    check("reads control names from the window", {"Notes", "Password", "Bold", "Send"} <= set(where), items)

    shots = []
    def snap(e):
        if e["kind"] == "status" and "Click Bold" in e["data"]["text"]:
            def go():
                time.sleep(1.25); from PIL import ImageGrab; ImageGrab.grab().save(TMP / "highlight.png"); shots.append(1)
            threading.Thread(target=go).start()
    r = play([("show_plan", {"steps": ["Write a note", "Press Bold"]}), at("Notes"), ("type_text", {"text": "halo dunia é😀"}), at("Bold"),
              ("finish", {"status": "done", "summary": "ok", "evidence": "The note shows the text and Bold was pressed"}), "Selesai."], during=snap)
    check("finishes a task through real Claude Code", r["status"] == "COMPLETED", r)
    check("typed the exact text", "text=halo dunia é😀" in target_log.read_text("utf-8"), happened()[-200:])
    check("clicked the safe button without asking", "clicked=Bold" in happened() and not asked)
    check("uses Sonnet and sends a picture after each action", "sonnet" in SEEN[0]["model"] and SEEN[-1]["images"] >= 3, SEEN[-1:])

    r = play([at("Send", ), "ok"], answer=False)
    check("Send asks first, and No means no", len(asked) == 1 and "clicked=Send" not in happened(), asked)
    asked.clear(); r = play([at("Send"), "done"], answer=True)
    check("Send works after Allow", "clicked=Send" in happened(), r)
    check("acting without proof is reported as not verified", r["status"] == "UNVERIFIED", r)

    r = play([at("Password"), ("type_text", {"text": "abc"}), "ok"])
    check("never types into a password field", "password typed" not in happened() and "password field" in SEEN[-1]["text"], SEEN[-1]["text"][:200])

    r = play([("finish", {"status": "done", "summary": "x", "evidence": ""}), "ok"])
    check("cannot say done without evidence", "NOT DONE" in SEEN[-1]["text"], SEEN[-1])

    asked.clear(); r = play([("Bash", {"command": "echo hi > made.txt"}), "ok"], answer=False)
    check("shell commands ask, with the exact command", asked and "echo hi > made.txt" in asked[0]["text"] and not (app.workdir / "made.txt").exists(), asked)
    asked.clear(); r = play([("Bash", {"command": "echo hi > made.txt"}), "ok"], answer=True)
    check("shell command runs after Allow", (app.workdir / "made.txt").exists(), SEEN[-1])

    # A real, unstamped input event is what a human hand looks like to Windows.
    before, took = happened(), []
    def grab(e):
        if e["kind"] == "status" and "Click Bait" in e["data"]["text"] and not took:
            until(lambda: app.guard.armed, 5); time.sleep(.3)
            t = time.perf_counter(); x, y = win.cursor(); win.move(x - 60, y - 40, magic=0)
            app.guard.stopped.wait(2); took.append((time.perf_counter() - t) * 1000)
    r = play([at("Bait"), "ok"], during=grab)
    time.sleep(1)
    check("touching the mouse stops it before the click", r["status"] == "CANCELLED" and "clicked=Bait" not in happened(), r)
    print(f"     stop reaction: {took[0]:.1f} ms" if took else "     no stop")

    took.clear(); n0 = len(happened())
    def esc(e):
        if e["kind"] == "status" and e["data"]["text"].startswith("Type") and not took:
            until(lambda: app.tools.actions >= 2, 8); time.sleep(.15); win.key_event(0x1B, magic=0); win.key_event(0x1B, True, magic=0); took.append(1)
    r = play([at("Notes"), ("type_text", {"text": "z" * 900}), "ok"], during=esc)
    time.sleep(.5); typed = happened().rsplit("text=", 1)[-1].count("z")
    check("Esc stops it in the middle of typing", r["status"] == "CANCELLED" and 0 < typed < 800, (r, typed))
    r = play(["Halo lagi."])
    check("works again right after a stop", r["status"] == "ANSWERED" and r["text"] == "Halo lagi.", r)

    # The web door.
    def hit(method, path, body=None, **h):
        c = http.client.HTTPConnection("127.0.0.1", 4790, timeout=10); c.request(method, path, body, {k.replace("_", "-"): v for k, v in h.items()}); x = c.getresponse(); d = x.read(); return x.status, x.headers, d
    ok = {"Cookie": f"skydive={app.cookie}", "Origin": "http://127.0.0.1:4790"}
    check("no cookie, no access", hit("GET", "/api/state")[0] == 403 and hit("POST", "/api/stop", "{}")[0] == 403)
    check("other websites are refused", hit("POST", "/api/stop", "{}", Cookie=ok["Cookie"], Origin="https://evil.example")[0] == 403 and hit("GET", "/api/state", Host="evil.example", Cookie=ok["Cookie"])[0] == 403)
    check("the model's key cannot press Allow", hit("POST", "/api/answer", "{}", Authorization=f"Bearer {app.mcp_token}")[0] == 403 and hit("POST", "/mcp", "{}")[0] == 401)
    check("no path escape", hit("GET", "/../config.py", Cookie=ok["Cookie"])[0] == 404 and hit("GET", "/%2e%2e/app.py", Cookie=ok["Cookie"])[0] == 404)
    s = hit("GET", f"/?k={app.key}"); check("shortcut key signs in", s[0] == 303 and "HttpOnly" in s[1]["Set-Cookie"])
    check("panel loads with a strict policy", b"SkyDive panel" in hit("GET", "/", **ok)[2] and "script-src 'self'" in hit("GET", "/", **ok)[1]["Content-Security-Policy"])
    check("tools need a running task", app.tools.call("click", {"x": 5, "y": 5, "target": "x"})["isError"])
finally:
    app.brain.kill(); target.kill()
    print("files:", TMP)
print("ALL PASSED" if not bad else f"{len(bad)} FAILED: {bad}")
os._exit(bool(bad))
