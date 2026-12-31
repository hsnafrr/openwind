# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""The localhost server: panel, API and the MCP endpoint Claude Code connects to."""
import json
import mimetypes
import queue
import threading
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from secrets import compare_digest
from urllib.parse import parse_qs, urlsplit

from . import __version__, config, instant
from .hands import Refused
from .mic import Mic

WEB = Path(__file__).parent / "web"
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
KNOCK = """<!doctype html><html lang="en"><meta charset="utf-8"><title>OpenWind</title><link rel="icon" href="data:,">
<h1>OpenWind has its own window</h1><p>It is opening now. You can close this tab.</p></html>""".encode()


def make_server(app):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version, sys_version = "OpenWind", ""

        def log_message(self, *_):
            pass

        # ---- replies ----
        def reply(self, code, body=b"", kind="application/json", extra=()):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                         ("Content-Security-Policy", CSP), ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"),
                         ("Referrer-Policy", "no-referrer"), ("Permissions-Policy", "microphone=(), camera=(), geolocation=()"), *extra):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def refuse(self, code, text):
            self.close_connection = True
            self.reply(code, {"error": text}, extra=[("Connection", "close")])

        # ---- who is asking ----
        def local(self):
            """Blocks DNS rebinding: only our own address is a valid Host."""
            return self.headers.get("Host") in (f"127.0.0.1:{app.port}", f"localhost:{app.port}")

        def signed_in(self):
            c = SimpleCookie(self.headers.get("Cookie", "")).get("openwind")
            return bool(c) and compare_digest(c.value.encode(), app.cookie.encode())

        def same_origin(self):
            return self.headers.get("Origin") in (f"http://127.0.0.1:{app.port}", f"http://localhost:{app.port}")

        # ---- GET ----
        def do_GET(self):
            url = urlsplit(self.path)
            if not self.local():
                return self.refuse(403, "Wrong host")
            if url.path == "/" and "k" in parse_qs(url.query):
                if not compare_digest(parse_qs(url.query)["k"][0].encode(), app.key.encode()):
                    return self.refuse(403, "Wrong key")
                return self.reply(303, b"", extra=[("Location", "/"), ("Set-Cookie", f"openwind={app.cookie}; HttpOnly; SameSite=Strict; Path=/")])
            if not self.signed_in():
                return self.knock(url.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            routes = {"/api/state": app.state, "/api/tasks": app.store.tasks, "/api/memories": app.store.memories,
                      "/api/account": app.account, "/api/skills": lambda: app.skills.search(q.get("q", ""), 40),
                      "/api/audit": lambda: app.store.audit(q.get("task", 0))}
            if url.path == "/api/events":
                return self.events()
            if url.path == "/api/audio":
                return self.audio()
            if url.path in routes:
                try:
                    return self.reply(200, routes[url.path]())
                except Exception as e:
                    return self.refuse(500, str(e))
            f = (WEB / ("index.html" if url.path == "/" else url.path.lstrip("/"))).resolve()
            if WEB.resolve() not in f.parents or not f.is_file():
                return self.refuse(404, "Not found")
            kind = {".js": "text/javascript", ".woff2": "font/woff2", ".svg": "image/svg+xml"}.get(f.suffix) or mimetypes.guess_type(f.name)[0]
            self.reply(200, f.read_bytes(), kind or "application/octet-stream")

        def knock(self, path):
            """Someone typed our address in a browser. That page gets no access, but the real panel opens.
            Browsers set Sec-Fetch-Site themselves, so another website cannot trigger this."""
            typed = self.headers.get("Sec-Fetch-Site") == "none" and self.headers.get("Sec-Fetch-Mode") == "navigate"
            if path != "/" or not typed:
                return self.refuse(403, "Open OpenWind from its shortcut")
            app.show_panel()
            self.reply(200, KNOCK, "text/html; charset=utf-8")

        def audio(self):
            """Hands-free: the Windows microphone as raw 16 kHz samples, so no browser permission is involved."""
            q = queue.Queue(100)

            def put(block):
                try:
                    q.put_nowait(block)
                except queue.Full:
                    pass
            mic = Mic(None, put)
            try:
                mic.start()
            except OSError as e:
                return self.refuse(503, str(e))
            try:
                self.stream("application/octet-stream")
                while True:
                    self.wfile.write(q.get(timeout=3))
                    self.wfile.flush()
            except (OSError, queue.Empty):
                pass  # the switch was turned off, the panel closed, or the microphone was unplugged
            finally:
                mic.stop()

        def stream(self, kind="text/event-stream"):
            self.send_response(200)
            for k, v in (("Content-Type", kind), ("Cache-Control", "no-store"), ("Connection", "close")):
                self.send_header(k, v)
            self.end_headers()
            self.close_connection = True

        def events(self):
            q = app.listen()
            try:
                self.stream()
                self.push({"kind": "state", "data": app.state()})
                while True:
                    try:
                        self.push(q.get(timeout=15))
                    except queue.Empty:
                        self.wfile.write(b": alive\n\n")
                        self.wfile.flush()
            except OSError:
                pass
            finally:
                app.unlisten(q)

        def push(self, obj, event=None):
            head = f"event: {event}\n" if event else ""
            self.wfile.write(f"{head}data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()

        # ---- POST ----
        def do_POST(self):
            path = urlsplit(self.path).path
            try:
                size = int(self.headers.get("Content-Length", 0))
            except ValueError:
                return self.refuse(400, "Bad length")
            if not self.local():
                return self.refuse(403, "Wrong host")
            if not 0 <= size <= 8_000_000:
                return self.refuse(413, "Too large")
            if path == "/mcp":
                if self.headers.get("Origin") or not compare_digest(self.headers.get("Authorization", "").encode(), f"Bearer {app.mcp_token}".encode()):
                    return self.refuse(401, "Not allowed")
                return self.mcp(self.rfile.read(size))
            if not self.signed_in() or not self.same_origin():
                return self.refuse(403, "Not allowed")
            raw = self.rfile.read(size)
            try:
                if path == "/api/stt":
                    text, lang = app.ear.hear(raw)
                    plain = bool(text) and app.cfg["mode"] == "act" and bool(instant.match(text, app.hands))
                    return self.reply(200, {"text": text, "language": lang, "instant": plain})
                data = json.loads(raw or b"{}")
                if not isinstance(data, dict):
                    raise ValueError("Expected an object")
                out = self.action(path, data)
                self.reply(404 if out is False else 200, {"ok": out is not False})
            except (Refused, ValueError, KeyError, TypeError) as e:
                self.refuse(400, str(e.args[0]) if e.args else "Bad request")
            except Exception as e:
                self.refuse(500, str(e))

        def action(self, path, d):
            if path == "/api/send":
                app.send(str(d["text"])[:20000], bool(d.get("screen", True)))
            elif path == "/api/stop":
                app.guard.stop("You pressed Stop")
            elif path == "/api/answer":
                app.answer(d["id"], d["value"])
            elif path == "/api/new":
                app.new_chat()
            elif path == "/api/resume":
                app.resume(d["id"])
            elif path == "/api/forget":
                app.store.forget(d["id"])
            elif path == "/api/warm":
                threading.Thread(target=app.ear.warm, daemon=True).start()
            elif path == "/api/ready":  # the user started typing
                threading.Thread(target=app.warm, daemon=True).start()
            elif path == "/api/mic":
                threading.Thread(target=app.listen_start if d["on"] is True else app.listen_stop, daemon=True).start()
            elif path == "/api/login":
                app.login()
            elif path == "/api/settings":
                for k, kind, ok in (("speak", bool, lambda v: True), ("send_screen", bool, lambda v: True),
                                    ("preview_ms", int, lambda v: 100 <= v <= 5000),
                                    ("model", str, lambda v: v in ("sonnet", "haiku", "opus")),
                                    ("mode", str, lambda v: v in ("act", "guide")), ("whisper_model", str, lambda v: v in ("base", "small")),
                                    ("language", str, lambda v: v in ("en", "id", "auto")), ("voice", str, lambda v: v in ("fast", "natural")), ("quiet_s", int, lambda v: v in (0, 5, 10, 20))):
                    if k in d and type(d[k]) is kind and ok(d[k]):
                        if k in ("model", "language") and app.cfg[k] != d[k]:
                            if app.guard.busy:
                                raise Refused("Stop the current task first")
                            app.brain.kill()
                            if k == "model":
                                app.info["model"] = d[k]
                        if k == "whisper_model" and app.cfg[k] != d[k]:
                            app.ear.model = None
                        app.cfg[k] = d[k]
                config.save(app.cfg)
                app.emit("state", app.state())
            else:
                return False

        # ---- MCP (streamable HTTP) ----
        def mcp(self, raw):
            try:
                m = json.loads(raw)
                method, rid, p = m["method"], m.get("id"), m.get("params") or {}
            except (ValueError, KeyError, TypeError, AttributeError):
                return self.refuse(400, "Bad request")
            if rid is None:
                return self.reply(202)
            if method == "initialize":
                return self.reply(200, {"jsonrpc": "2.0", "id": rid, "result": {
                    "protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                    "serverInfo": {"name": "openwind", "version": __version__}}})
            if method == "ping":
                return self.reply(200, {"jsonrpc": "2.0", "id": rid, "result": {}})
            if method == "tools/list":
                return self.reply(200, {"jsonrpc": "2.0", "id": rid, "result": {"tools": app.tools.listing()}})
            if method != "tools/call":
                return self.reply(200, {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Unknown method"}})
            # A click may wait minutes for the user's yes, so keep the line warm.
            box = queue.Queue()

            def work():
                try:
                    box.put(app.tools.call(p.get("name"), p.get("arguments") or {}))
                except Exception as e:
                    box.put({"content": [{"type": "text", "text": f"NOT DONE: internal error: {e}"}], "isError": True})

            threading.Thread(target=work, daemon=True).start()
            try:
                self.stream()
                while True:
                    try:
                        return self.push({"jsonrpc": "2.0", "id": rid, "result": box.get(timeout=10)}, "message")
                    except queue.Empty:
                        self.wfile.write(b": waiting\n\n")
                        self.wfile.flush()
            except OSError:
                pass

    class Server(ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = False

        def handle_error(self, request, address):
            pass  # a browser tab that closes mid-answer is not news

    return Server(("127.0.0.1", app.port), Handler)
