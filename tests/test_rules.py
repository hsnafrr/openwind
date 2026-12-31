"""Rules that must hold without a screen, a model or a network."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ.setdefault("SKYDIVE_HOME", tempfile.mkdtemp())
from skydive import guard, risk, skills, store, win  # noqa: E402

NOTE = {"title": "Untitled - Notepad", "process": "notepad.exe"}
WA = {"title": "WhatsApp", "process": "whatsapp.exe"}
WEB = {"title": "Shop - Edge", "process": "msedge.exe"}
TERM = {"title": "PowerShell", "process": "windowsterminal.exe"}
EDIT = {"name": "Text editor", "type": "edit", "password": False}


class Risk(unittest.TestCase):
    def test_clicks(self):
        for name in ("Send", "Kirim", "Bayar sekarang", "Delete file", "Place order", "Hapus", "Log out", "Allow once", "Don't save"):
            self.assertEqual(risk.click(name, "x", "a.exe")[0], "ask", name)
        for name in ("File", "Next page", "Search", "Bold", "Sender name", "Payload", "Pengirim", "Settings"):
            self.assertIsNone(risk.click(name, name, "a.exe"), name)

    def test_the_model_cannot_hide_a_risky_button(self):
        self.assertEqual(risk.click("Pay now", "Next", "a.exe", model_risky=False)[0], "ask")
        self.assertEqual(risk.click("", "Send button", "a.exe")[0], "ask")

    def test_enter(self):
        self.assertEqual(risk.keys("enter", WA, EDIT)[0], "ask")
        self.assertEqual(risk.keys("enter", WEB, EDIT)[0], "ask")
        self.assertEqual(risk.keys("enter", TERM, None)[0], "ask")
        self.assertEqual(risk.keys("ctrl+enter", NOTE, EDIT)[0], "ask")
        self.assertIsNone(risk.keys("enter", NOTE, EDIT))
        self.assertIsNone(risk.keys("enter", WEB, {"name": "Address and search bar", "type": "edit"}))
        self.assertIsNone(risk.keys("ctrl+s", NOTE, EDIT))
        self.assertEqual(risk.keys("alt+f4", NOTE, EDIT)[0], "ask")
        self.assertEqual(risk.keys("delete", {"title": "Documents", "process": "explorer.exe"}, {"name": "cv.pdf", "type": "item"})[0], "ask")

    def test_typing(self):
        self.assertEqual(risk.typing("hello", NOTE, {"password": True})[0], "refuse")
        self.assertEqual(risk.typing("4111 1111 1111 1111", NOTE, EDIT)[0], "refuse")
        self.assertEqual(risk.typing("password: hunter2", NOTE, EDIT)[0], "refuse")
        self.assertEqual(risk.typing("dir", TERM, EDIT)[0], "ask")
        self.assertEqual(risk.typing("hi\nthere", WA, EDIT)[0], "ask")
        self.assertIsNone(risk.typing("hi\nthere", NOTE, EDIT))

    def test_urls(self):
        for bad in ("file:///C:/x", "javascript:alert(1)", "ms-settings:", "C:\\x.exe"):
            self.assertEqual(risk.url(bad)[0], "refuse", bad)
        self.assertEqual(risk.url("https://a.b/?d=" + "x" * 300)[0], "ask")
        self.assertIsNone(risk.url("https://wikipedia.org/wiki/Bali"))

    def test_files_and_shell(self):
        free = [Path("C:/Users/me/.claude/skills")]
        self.assertIsNone(risk.builtin("Read", {"file_path": "C:\\Users\\me\\.claude\\skills\\a\\SKILL.md"}, free))
        for tool, args in (("Read", {"file_path": "C:/Users/me/.claude/skills/../.credentials.json"}), ("Read", {"file_path": "C:/Users/me/.claude/skills/a/.env"}),
                           ("Read", {"file_path": "C:/Users/me/.claude/skills-evil/x"}), ("Bash", {"command": "ls"}), ("Write", {}), ("Edit", {}), ("Unknown", {})):
            self.assertEqual(risk.builtin(tool, args, free)[0], "ask", (tool, args))


class Memory(unittest.TestCase):
    def setUp(self):
        self.s = store.Store(":memory:")

    def test_relevant_dedupe_forget(self):
        self.s.remember("fact", "Hasan works with React")
        self.s.remember("fact", "The cat is called Miso")
        self.s.remember("preference", "Reports are always PDF")
        a = self.s.remember("fact", "hasan works with react")
        self.assertEqual(len(self.s.memories()), 3)
        got = [m["content"] for m in self.s.relevant("build a react page")]
        self.assertIn("hasan works with react", got)
        self.assertIn("Reports are always PDF", got)
        self.assertNotIn("The cat is called Miso", got)
        self.assertTrue(self.s.forget(a))

    def test_no_secrets(self):
        for bad in ("my password is hunter2", "sk-" + "a1b2c3d4" * 4, "card 4111 1111 1111 1111", "kata sandi adalah rahasia"):
            with self.assertRaises(ValueError):
                self.s.remember("fact", bad)

    def test_interrupted_after_a_crash(self):
        path = Path(tempfile.mkdtemp()) / "x.db"
        one = store.Store(path)
        tid = one.new_task("write a list")
        one.update_task(tid, status="EXECUTING")
        one.db.close()
        two = store.Store(path)
        self.assertEqual(two.task(tid)["status"], "INTERRUPTED")
        two.db.close()


class SkillFiles(unittest.TestCase):
    def test_parse_search_load(self):
        root = Path(tempfile.mkdtemp())
        for name, head in (("graphify", "description: >\n  Turn a folder into\n  a knowledge graph"), ("pdf", 'description: "Read PDF files"')):
            (root / "skills" / name).mkdir(parents=True)
            (root / "skills" / name / "SKILL.md").write_text(f"---\nname: {name}\n{head}\n---\nDo it with $ARGUMENTS", "utf-8")
        s = skills.Skills(root=root)
        self.assertEqual(s.items["graphify"]["description"], "Turn a folder into a knowledge graph")
        self.assertEqual(s.search("knowledge graph")[0]["name"], "graphify")
        self.assertIn("Do it with .", s.load("/graphify", "."))
        with self.assertRaises(KeyError):
            s.load("graphfy")


class Brake(unittest.TestCase):
    def make(self):
        g = guard.Guard.__new__(guard.Guard)
        import threading
        g.on_stop, g.stopped, g.busy, g.armed = (lambda r: None), threading.Event(), True, True
        g.anchor, g.last_human, g.reason, g.hooked = (100, 100), 0, "", True
        return g

    def test_human_mouse(self):
        g = self.make(); g.mouse(103, 100, True, False); self.assertFalse(g.stopped.is_set())
        g.mouse(120, 100, True, False); self.assertTrue(g.stopped.is_set())
        g = self.make(); g.mouse(100, 100, False, False); self.assertTrue(g.stopped.is_set(), "a click without movement")

    def test_own_events_do_not_stop(self):
        g = self.make(); g.mouse(900, 500, True, True); g.key(0x41, True); g.key(0x1B, True)
        self.assertFalse(g.stopped.is_set())

    def test_keys(self):
        g = self.make(); g.key(0x41, False); self.assertTrue(g.stopped.is_set())
        g = self.make(); g.armed = False; g.key(0x41, False); self.assertFalse(g.stopped.is_set())
        g.key(0x1B, False); self.assertTrue(g.stopped.is_set(), "Esc works even while thinking")

    def test_no_brake_no_hands(self):
        g = self.make(); g.armed, g.hooked = False, False
        with self.assertRaises(guard.Stopped):
            g.arm()


class OwnPanel(unittest.TestCase):
    def test_refuses_its_own_panel_before_hiding_it(self):
        from types import SimpleNamespace as NS
        from unittest import mock
        from skydive.tools import Tools
        hidden = []
        app = NS(guard=NS(check=lambda: None), overlay=NS(clear_target=lambda: None), log=lambda *a: None,
                 is_panel=lambda h: h == 7, panel=hidden.append, cfg={"max_actions": 5})
        t = Tools(app)
        with mock.patch.object(win, "window_at", lambda x, y: {"hwnd": 7}), mock.patch.object(win, "mouse_event") as sent:
            for name, args in (("click", dict(x=5, y=5, target="Allow once")), ("scroll", dict(x=5, y=5, amount=1)),
                               ("drag", dict(x1=5, y1=5, x2=9, y2=9, target="x"))):
                out = t.call(name, args)
                self.assertTrue(out["isError"] and "own panel" in out["content"][0]["text"], name)
        sent.assert_not_called()
        self.assertEqual((hidden, t.actions), ([False] * 3, 0))


class Keys(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(win.parse_keys("ctrl+shift+s"), [0x11, 0x10, 0x53])
        with self.assertRaises(ValueError):
            win.parse_keys("ctrl+banana")


if __name__ == "__main__":
    unittest.main()
