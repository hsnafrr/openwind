# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Reads names and positions of controls through Windows UI Automation.

This is how OpenWind knows a button says "Send" without trusting the model's word for it.
"""
import queue
import threading

from . import win

CLICKABLE = {50000: "button", 50002: "checkbox", 50003: "combo", 50004: "edit", 50005: "link", 50007: "item",
             50011: "menu item", 50013: "radio", 50019: "tab", 50020: "text", 50024: "tree item",
             50029: "data item", 50030: "document", 50031: "split button"}


class UIA:
    def __init__(self):
        self.q = queue.Queue()
        self.ok = None
        threading.Thread(target=self._run, daemon=True, name="uia").start()

    def _ask(self, fn, timeout, default):
        if self.ok is False:
            return default
        box, done = [default], threading.Event()
        self.q.put((fn, box, done))
        if not done.wait(timeout):
            done.set()  # nobody is waiting any more: skip it if it has not started
            return default
        return box[0]

    def _run(self):
        try:
            import comtypes
            import comtypes.client
            comtypes.CoInitialize()
            self.m = comtypes.client.GetModule("UIAutomationCore.dll")
            self.a = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}",
                                                  interface=self.m.IUIAutomation)
            self.walker = self.a.ControlViewWalker
            self.ok = True
        except Exception:
            self.ok = False
        while True:
            fn, box, done = self.q.get()
            try:
                if self.ok and not done.is_set():
                    box[0] = fn()
            except Exception:
                pass
            done.set()

    def _describe(self, e):
        r = e.CurrentBoundingRectangle
        return {"name": (e.CurrentName or "").strip()[:200], "type": CLICKABLE.get(e.CurrentControlType, "other"),
                "rect": (r.left, r.top, r.right, r.bottom), "password": bool(e.CurrentIsPassword)}

    def at(self, x, y):
        def fn():
            e = self.a.ElementFromPoint(self.m.tagPOINT(x, y))
            info = self._describe(e)
            names, node = [info["name"]], e
            for _ in range(3):  # an icon inside a button: the button has the name
                node = self.walker.GetParentElement(node)
                if not node:
                    break
                if node.CurrentControlType in (50000, 50005, 50007, 50011, 50031):
                    names.append((node.CurrentName or "")[:200])
                    if not info["name"] or info["type"] in ("text", "other"):
                        info.update(self._describe(node))
                    break
            info["names"] = " | ".join(n for n in names if n)
            return info
        return self._ask(fn, 2, None)

    def focused(self):
        return self._ask(lambda: self._describe(self.a.GetFocusedElement()), 2, None)

    def _request(self):
        """What to fetch, and only for controls a person could use. Asking for less is what makes it quick."""
        a = self.a
        req = a.CreateCacheRequest()
        for prop in (30001, 30003, 30005, 30019, 30045, 30086):  # rectangle, type, name, is password, value, toggle
            req.AddProperty(prop)
        kinds = None
        for t in CLICKABLE:
            one = a.CreatePropertyCondition(30003, t)
            kinds = one if kinds is None else a.CreateOrCondition(kinds, one)
        usable = a.CreateAndCondition(a.CreatePropertyCondition(30022, False), a.CreatePropertyCondition(30016, True))
        return a.CreateAndCondition(usable, kinds), req

    def elements(self, hwnds, limit=150, timeout=1.5):
        """Named controls of these windows, front to back, or None when the app is too slow to say."""
        def fn():
            if not hasattr(self, "ask"):
                self.ask = self._request()
            out, (sw, sh) = [], win.screen_size()
            for hwnd in hwnds:
                found = self.a.ElementFromHandle(hwnd).FindAllBuildCache(self.m.TreeScope_Descendants, *self.ask)
                for i in range(min(found.Length, 1500)):
                    e = found.GetElement(i)
                    kind, r = CLICKABLE.get(e.CachedControlType), e.CachedBoundingRectangle
                    name = " ".join((e.CachedName or "").split())
                    cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
                    if not kind or not (name or kind == "edit") or r.right <= r.left or r.bottom <= r.top or not (0 <= cx < sw and 0 <= cy < sh):
                        continue
                    item = {"kind": kind, "name": name[:120], "rect": (r.left, r.top, r.right, r.bottom), "hwnd": hwnd}
                    if e.CachedIsPassword:
                        item["kind"] = "password field"
                    elif kind in ("edit", "combo"):
                        value = e.GetCachedPropertyValue(30045)
                        item["value"] = " ".join(value.split())[:80] if isinstance(value, str) else ""
                    elif kind == "checkbox":
                        item["value"] = {0: "off", 1: "on"}.get(e.GetCachedPropertyValue(30086), "")
                    out.append(item)
                    if len(out) >= limit:
                        return out
            return out
        return self._ask(fn, timeout, None)
