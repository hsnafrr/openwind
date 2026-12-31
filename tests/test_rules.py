# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Rules that must hold without a screen, a model or a network."""
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ.setdefault("OPENWIND_HOME", tempfile.mkdtemp())
from openwind import brain, guard, hands, instant, risk, skills, store, win  # noqa: E402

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


class Lines(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(hands.parse(">> click #4"), ("click", False, ["#4"]))
        self.assertEqual(hands.parse('>> click! 10 20 "Send"'), ("click", True, ["10", "20", "Send"]))
        self.assertEqual(hands.parse(r'>> type "a \"b\"\nc"')[2], ['a "b"\nc'])
        self.assertEqual(hands.parse(r'>> type "C:\Users\me"')[2], [r"C:\Users\me"])
        self.assertIsInstance(hands.parse('>> click "4"')[2][0], hands.Quoted)
        for bad in ("click #4", ">>", "> > click"):
            with self.assertRaises(hands.Refused):
                hands.parse(bad)

    def test_streamed_text_and_commands_are_told_apart(self):
        whole = 'Oke, 3 > 2.\n>> open "Notepad"\n\n>> type "a >> b"\nSelesai ya.'
        for size in (1, 2, 3, 7, 400):
            text, lines = [], []
            s = brain.Splitter(text.append, lines.append)
            for i in range(0, len(whole), size):
                s.feed(whole[i:i + size])
            s.flush()
            self.assertEqual(lines, ['>> open "Notepad"', '>> type "a >> b"'], size)
            self.assertEqual("".join(text), "Oke, 3 > 2.\nSelesai ya.", size)


class Instant(unittest.TestCase):
    H = SimpleNamespace(scrolled=("down", 5), ALIAS=hands.Hands.ALIAS, apps={"Calculator": "c", "Notepad": "n", "Google Chrome": "g", "Word": "w", "WordPad": "p"})
    H.app_named = lambda name, strict=False: hands.Hands.app_named(Instant.H, name, strict)

    def test_plain_requests(self):
        for said, want in {"Open Calculator": '>> open "Calculator"', "volume down": ">> media volumedown", "new tab": ">> press ctrl+t", "search fried rice on YouTube": '>> url "https://www.youtube.com/results?search_query=fried+rice"', "Buka kalkulator": '>> open "Calculator"', "tolong buka notepad dong.": '>> open "Notepad"', "open Chrome please": '>> open "Google Chrome"',
                           "buka calculatur": '>> open "Calculator"', "scroll down": ">> scroll down 5", "gulir ke atas sedikit": ">> scroll up 2", "Lagi": ">> scroll down 5", "tab baru": ">> press ctrl+t",
                           "press ctrl+s": ">> press ctrl+s", "tekan ctrl shift t": ">> press ctrl+shift+t", 'ketik "Halo Dunia"': '>> type "Halo Dunia"',
                           "buka tokopedia.com": '>> url "tokopedia.com"', "open youtube": '>> url "https://youtube.com"', "Kecilkan suaranya": ">> media volumedown",
                           "cari resep nasi goreng di youtube": '>> url "https://www.youtube.com/results?search_query=resep+nasi+goreng"',
                           "search google for hujan hari ini": '>> url "https://www.google.com/search?q=hujan+hari+ini"'}.items():
            self.assertEqual(instant.match(said, self.H), [want], said)

    def test_anything_more_goes_to_the_model(self):
        for said in ("Buka kalkulator dan hitung 128 x 46", "open Notepad and write a list", "buka email dari Budi", "open the second result", "what is on my screen?",
                     "press the send button", "type hello to Budi", "delete this", "scroll to the comments", "press win+r", "press delete", "buka notepad lalu tulis halo",
                     "save it as report", "back up my files", "", "open report.exe"):
            self.assertIsNone(instant.match(said, self.H), said)


class OwnPanel(unittest.TestCase):
    def test_refuses_its_own_panel(self):
        app = SimpleNamespace(guard=SimpleNamespace(check=lambda: None, sleep=lambda s: None), is_panel=lambda h: h == 7, panel=lambda v: None, cfg={"max_actions": 5, "mode": "act"})
        h = hands.Hands.__new__(hands.Hands)
        h.app = app
        h.reset()
        with mock.patch.object(win, "window_at", lambda x, y: {"hwnd": 7}), mock.patch.object(win, "rect", lambda _: (0, 0, 9, 9)), mock.patch.object(win, "mouse_event") as sent:
            for line in ('>> click 5 5 "Allow once"', ">> scroll down 1 5 5", ">> drag 5 5 9 9"):
                with self.assertRaisesRegex(hands.Refused, "own panel"):
                    h.run(line)
        sent.assert_not_called()
        self.assertEqual(h.actions, 0)


class Keys(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(win.parse_keys("ctrl+shift+s"), [0x11, 0x10, 0x53])
        with self.assertRaises(ValueError):
            win.parse_keys("ctrl+banana")


class Credit(unittest.TestCase):
    def test_the_maker_is_named(self):
        root = Path(__file__).resolve().parent.parent
        self.assertIn("GNU AFFERO GENERAL PUBLIC LICENSE", (root / "LICENSE").read_text("utf-8"))
        files = [root / f for f in ("NOTICE.md", "README.md", "pyproject.toml", "tests/target.cs")]
        for d, kinds in (("openwind", ("*.py",)), ("openwind/web", ("*.js", "*.css", "*.html")), ("tests", ("*.py",))):
            files += [f for k in kinds for f in (root / d).glob(k)]
        for f in files:
            self.assertIn("Made by Hasan Aufar", f.read_text("utf-8"), f.name)
        self.assertIn('<p id="credit">Made by Hasan Aufar</p>', (root / "openwind/web/index.html").read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
