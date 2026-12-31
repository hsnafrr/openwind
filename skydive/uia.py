"""Reads names and positions of controls through Windows UI Automation.

This is how SkyDive knows a button says "Send" without trusting the model's word for it.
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
        done.wait(timeout)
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
                if self.ok:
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

    def elements(self, hwnd, limit=140):
        def fn():
            m, a = self.m, self.a
            req = a.CreateCacheRequest()
            for pid in (30001, 30003, 30005):  # rectangle, type, name
                req.AddProperty(pid)
            cond = a.CreateAndCondition(a.CreatePropertyCondition(30022, False), a.CreatePropertyCondition(30016, True))
            found = a.ElementFromHandle(hwnd).FindAllBuildCache(m.TreeScope_Descendants, cond, req)
            out, (sw, sh) = [], win.screen_size()
            for i in range(min(found.Length, 1500)):
                e = found.GetElement(i)
                name, kind = (e.CachedName or "").strip(), CLICKABLE.get(e.CachedControlType)
                r = e.CachedBoundingRectangle
                if not kind or not (name or kind == "edit") or r.right <= r.left or r.bottom <= r.top:
                    continue
                cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
                if 0 <= cx < sw and 0 <= cy < sh:
                    vx, vy = win.to_view(cx, cy)
                    out.append(f'{kind} "{name[:90]}" at ({vx}, {vy})')
                if len(out) >= limit:
                    break
            return out
        return self._ask(fn, 6, None)
