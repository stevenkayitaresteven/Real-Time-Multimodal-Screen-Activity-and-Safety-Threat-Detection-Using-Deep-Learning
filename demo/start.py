#!/usr/bin/env python3
"""Start the ScreenGuard Live Lab and open it in the browser.

    Windows:      demo\\start.bat        (or: py demo\\start.py)
    macOS/Linux:  sh demo/start.sh       (or: python3 demo/start.py)

Any option is passed on to demo/server.py, for example:
    --model demo/models/screenguard_desktop.onnx   the desktop model (fewer false alarms on the guided tour)
    --port 8001                                    another port (a busy port is skipped automatically)
    --host 0.0.0.0                                 let other computers on the network join
    --no-browser                                   do not open a browser window

Runs the demo with the Python that demo/install.py set up (and runs the installer first if needed).
Stop it with Ctrl+C.
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import install  # noqa: E402  (same folder: shared paths and helpers)

DEMO, ROOT, WINDOWS, MACOS = install.DEMO, install.ROOT, install.WINDOWS, install.MACOS
NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # the demo is local: never via a proxy


def option(args, name, default=None):
    for i, a in enumerate(args):
        if a == name and i + 1 < len(args):
            return args[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return default


def pick_port(host: str, port: int, tries: int = 20) -> int:
    bind = "" if host in ("0.0.0.0", "::") else host
    for p in range(port, port + tries):
        with socket.socket(socket.AF_INET6 if ":" in bind else socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((bind, p))
                return p
            except OSError:
                continue
    return port  # let the server report it


def chromium_browser():
    """Chrome or Edge if installed: the demo's tab capture is built for Chromium browsers."""
    if WINDOWS:
        roots = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
        for rel in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
            for r in filter(None, roots):
                if (Path(r) / rel).is_file():
                    return [str(Path(r) / rel)]
        return None
    if MACOS:
        for app in ("Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser"):
            if Path(f"/Applications/{app}.app").exists() or (Path.home() / f"Applications/{app}.app").exists():
                return ["open", "-a", app]
        return None
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"):
        if shutil.which(name):
            return [shutil.which(name)]
    return None


def open_browser(url: str) -> None:
    cmd = chromium_browser()
    if cmd:
        try:
            kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
            if not WINDOWS:
                kw["start_new_session"] = True
            subprocess.Popen(cmd + [url], **kw)
            return
        except OSError:
            pass
    webbrowser.open(url)


def wait_until_up(url: str, proc: subprocess.Popen, timeout: float = 120.0) -> bool:
    t_end = time.time() + timeout
    while time.time() < t_end:
        if proc.poll() is not None:
            return False
        try:
            with NO_PROXY.open(url + "/api/info", timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:  # noqa: BLE001  (not up yet)
            time.sleep(0.4)
    return False


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    browser = "--no-browser" not in args
    args = [a for a in args if a not in ("--no-browser", "--open")]

    vpy = install.venv_python(install.venv_dir(option(args, "--venv")))
    args = [a for i, a in enumerate(args) if a != "--venv" and not (i and args[i - 1] == "--venv")
            and not a.startswith("--venv=")]
    if not install.venv_works(vpy):
        install.say("The demo is not installed yet; running the installer first.")
        code = subprocess.call([sys.executable, str(DEMO / "install.py")])
        if code != 0 or not install.venv_works(vpy):
            return code or 1

    host = option(args, "--host", "127.0.0.1")
    want = int(option(args, "--port", "8000"))
    port = pick_port(host, want)
    args = [a for i, a in enumerate(args) if a != "--port" and not (i and args[i - 1] == "--port")
            and not a.startswith("--port=")]
    url = f"http://{'localhost' if host in ('0.0.0.0', '::') else host}:{port}"

    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    cmd = [str(vpy), str(DEMO / "server.py"), "--port", str(port), *args]
    install.say("Starting the ScreenGuard Live Lab (stop it with Ctrl+C) ...")
    proc = subprocess.Popen(cmd, env=env, cwd=str(ROOT))
    try:
        if wait_until_up(url, proc):
            install.say("")
            install.say(f"  Live Lab:  {url}")
            install.say(f"  A second person on this computer: open {url} in another browser window and sign in")
            install.say("  with another name.")
            install.say("")
            if browser:
                open_browser(url)
        return proc.wait()
    except KeyboardInterrupt:
        install.say("\nStopping ...")
        try:
            proc.wait(timeout=5)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        return 0


if __name__ == "__main__":
    sys.exit(main())
