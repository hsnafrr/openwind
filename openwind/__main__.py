# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
import argparse
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

if sys.platform != "win32":
    sys.exit("OpenWind currently runs on Windows only.")

from . import __version__, config, win  # noqa: E402


# The panel shows one local page, so everything Edge starts for browsing the web is left out.
# Do not add --in-process-gpu to save more: on some computers it leaves the window blank.
LEAN = ["--disable-extensions", "--disable-background-networking", "--disable-component-update", "--disable-sync", "--disable-default-apps",
        "--autoplay-policy=no-user-gesture-required",  # or it stays silent until the panel was clicked once
        "--no-pings", "--renderer-process-limit=1", "--allow-browser-signin=false",
        "--disable-features=msEdgeSidebarV2,msHubApps,msUndersideButton,Translate,msEdgeShopping,msWalletCheckout,OptimizationHints,"
        "MediaRouter,SpareRendererForSitePerProcess,msEdgeCollections,msStartupBoost"]


def open_panel(url):
    """An Edge or Chrome app window with its own profile, so background audio is not throttled."""
    w, h = 430, 720
    for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "")):
        for exe in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            if base and (Path(base) / exe).is_file():
                return subprocess.Popen([str(Path(base) / exe), f"--app={url}", f"--user-data-dir={config.HOME / 'panel'}",
                                         f"--window-size={w},{h}", "--window-position=20,20", "--no-first-run", "--no-default-browser-check",
                                         "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                                         "--disable-backgrounding-occluded-windows", *LEAN,
                                         # the online voices live in one of these extensions; without them the panel is 50 MB lighter
                                         *([] if config.load()["voice"] == "natural" else ["--disable-component-extensions-with-background-pages"])])
    webbrowser.open(url)
    return None


def shortcut():
    """An OpenWind icon on the Desktop. pythonw, so no console window comes along."""
    pyw = Path(sys.executable).with_name("pythonw.exe")
    env = {**os.environ, "OW_EXE": str(pyw if pyw.is_file() else sys.executable), "OW_DIR": str(Path(__file__).parent.parent),
           "OW_ICON": str(Path(__file__).parent / "web" / "icon.ico")}
    ps = ("$f=Join-Path ([Environment]::GetFolderPath('Desktop')) 'OpenWind.lnk';$s=(New-Object -ComObject WScript.Shell).CreateShortcut($f);"
          "$s.TargetPath=$env:OW_EXE;$s.Arguments='-m openwind';$s.WorkingDirectory=$env:OW_DIR;$s.IconLocation=$env:OW_ICON;"
          "$s.Description='OpenWind';$s.Save();$f")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env, capture_output=True, text=True)
    sys.exit(r.stderr.strip() or "Could not create the shortcut") if r.returncode or not r.stdout.strip() else print("Created", r.stdout.strip())


def main():
    if sys.stdout is None:  # started from the Desktop icon: there is no console to print to
        config.HOME.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(config.HOME / "openwind.log", "a", encoding="utf-8", buffering=1)
    p = argparse.ArgumentParser(prog="openwind", description="A local desktop agent powered by your own Claude Code.")
    p.add_argument("--no-window", action="store_true", help="print the address instead of opening the panel")
    p.add_argument("--port", type=int)
    p.add_argument("--shortcut", action="store_true", help="put an OpenWind icon on the Desktop")
    p.add_argument("--version", action="version", version=__version__)
    a = p.parse_args()
    if a.shortcut:
        return shortcut()
    cfg = config.load()
    if a.port:
        cfg["port"] = a.port
    keyfile = config.HOME / "run" / "key"

    from .app import App
    from .server import make_server
    import socket
    with socket.socket() as s:
        s.settimeout(.5)
        if s.connect_ex(("127.0.0.1", cfg["port"])) == 0:
            if keyfile.is_file():
                print("OpenWind is already running. Opening its panel.")
                open_panel(f"http://127.0.0.1:{cfg['port']}/?k={keyfile.read_text()}")
                return
            sys.exit(f"Port {cfg['port']} is in use. Try --port 4788.")

    app = App(cfg)
    server = make_server(app)
    keyfile.parent.mkdir(parents=True, exist_ok=True)
    keyfile.write_text(app.key)
    url = f"http://127.0.0.1:{app.port}/?k={app.key}"
    app.open_window = lambda: open_panel(url)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=app.get_ready, daemon=True).start()
    print(f"OpenWind {__version__} is running. {len(app.skills.items)} skills found. Close the panel to quit.")
    if not app.guard.hooked:
        print("Warning: the emergency stop could not start, so mouse control is disabled.")
    try:
        started, proc = time.monotonic(), None if a.no_window else open_panel(url)
        if a.no_window:
            print(url)
        if proc:
            proc.wait()
        if proc and time.monotonic() - started < 5:  # an Edge that was still closing took the window over
            time.sleep(5)
            while app._panel_window():
                time.sleep(1)
        elif not proc:
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        app.guard.stop("OpenWind closed")
        app.brain.kill()
        keyfile.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
