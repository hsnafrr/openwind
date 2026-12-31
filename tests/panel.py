"""Checks the real panel window: it hides, returns, and cannot be clicked by SkyDive. python tests/panel.py"""
import sys,time,os,subprocess,threading
sys.path.insert(0,str(__import__("pathlib").Path(__file__).resolve().parent.parent)); os.environ["SKYDIVE_HOME"]=__import__("tempfile").mkdtemp(prefix="skydive-panel-")
from skydive import config,win; from skydive.app import App; from skydive.server import make_server; from skydive.__main__ import open_panel
app=App({**config.DEFAULTS,"port":4792}); srv=make_server(app); threading.Thread(target=srv.serve_forever,daemon=True).start()
p=open_panel(f"http://127.0.0.1:4792/?k={app.key}")
def find(): return [h for h in win.windows() if app.is_panel(h) and "msedge" in win.process_name(h)]
for _ in range(150):
    if find(): break
    time.sleep(.1)
h=find(); print("panel",len(h),"process alive",p.poll() is None); time.sleep(2)
print("listeners",len(app.listeners))
app.panel(False); time.sleep(.6); print("minimised",bool(win.user32.IsIconic(h[0])))
app.panel(True); time.sleep(.6); print("restored",not win.user32.IsIconic(h[0]))
r=win.W.RECT(); win.user32.GetWindowRect(win.W.HWND(h[0]),win.C.byref(r)); cx,cy=(r.left+r.right)//2,(r.top+r.bottom)//2; print("rect",r.left,r.top,r.right,r.bottom)
spots=[(x,y) for x in range(r.left+40,r.right-30,60) for y in range(r.top+60,r.bottom-30,60) if app.is_panel(win.window_at(x,y)["hwnd"])]
print("visible spots",len(spots))
app.guard.begin(); app.guard.hooked=False  # with the brake off, SkyDive cannot touch the mouse even if the check fails
said=app.tools.call("click",dict(zip("xy",win.to_view(*spots[0])),target="x"))["content"][0]["text"] if spots else "panel is covered by another window, try again"
ok="own panel" in said and app.tools.actions==0; print("PASS refuses to click itself" if ok else "FAIL "+said); app.guard.end()
subprocess.run(["taskkill","/T","/F","/PID",str(p.pid)],capture_output=True); os._exit(not ok)
