#!/usr/bin/env python3
"""Install everything the ScreenGuard Live Lab needs, on Windows, macOS or Linux.

    Windows:      demo\\install.bat        (or: py demo\\install.py)
    macOS/Linux:  sh demo/install.sh       (or: python3 demo/install.py)

Steps (safe to run again; work already done is reused):
  1. Python: checks this Python (3.9 or newer, 64-bit). If it is not suitable, finds another one on the computer.
  2. A private virtual environment, so nothing is installed into the system Python:
     Windows: %USERPROFILE%\\.screenguard\\venv (a short path; long paths break some Windows tools),
     macOS/Linux: demo/.venv
  3. The demo's packages (demo/requirements.txt): ONNX Runtime, FastAPI, NumPy, Pillow. No PyTorch.
  4. Optional NSFW expert (NudeNet). If it cannot be installed, the demo runs without it.
  5. Tesseract OCR: found where it is usually installed, or installed with the system's package manager after
     asking. Without it the demo reads the page's own text instead of OCR.
  6. A self-test with the shipped model.

Options:
  --yes            answer "yes" to every question (installs Tesseract without asking)
  --no-tesseract   do not look for or install Tesseract
  --no-nsfw        do not install NudeNet
  --with-torch     also install PyTorch (CPU), for Grad-CAM in "Why?" (otherwise an occlusion map is shown)
  --python PATH    use this Python for the virtual environment
  --venv DIR       put the virtual environment here
  --check          only run the self-test

Only the Python standard library is used, so this runs before anything is installed.
"""
from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import List, Optional, Tuple

DEMO = Path(__file__).resolve().parent
ROOT = DEMO.parent
WINDOWS = os.name == "nt"
MACOS = sys.platform == "darwin"
MIN_PY = (3, 9)
NEWEST_TESTED = (3, 14)
# Interpreters to look for, most dependable wheels first
PREFERRED = [(3, 12), (3, 11), (3, 13), (3, 10), (3, 14), (3, 9)]


# --------------------------------------------------------------------------------------------- output helpers
def say(msg: str = "") -> None:
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:  # a console that cannot show a character must not stop the installer
        print(msg.encode("ascii", "replace").decode("ascii"), flush=True)


def step(n: int, title: str) -> None:
    say("")
    say(f"[{n}/6] {title}")


def ask(question: str, yes: bool, default: bool = True) -> bool:
    if yes:
        return True
    if not sys.stdin or not sys.stdin.isatty():
        return False
    hint = "[Y/n]" if default else "[y/N]"
    try:
        a = input(f"      {question} {hint} ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        say("")
        return False
    return default if not a else a.startswith("y")


def run(cmd: List[str], quiet: bool = False, **kw) -> int:
    if not quiet:
        say("      $ " + " ".join(f'"{c}"' if " " in c else c for c in cmd))
    try:
        if quiet:
            return subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw).returncode
        return subprocess.run(cmd, **kw).returncode
    except (OSError, ValueError) as exc:
        say(f"      could not run {cmd[0]}: {exc}")
        return 127


def output(cmd: List[str], timeout: float = 60, **kw) -> subprocess.CompletedProcess:
    """Run ``cmd`` and capture its output as UTF-8 (Python children are told to write UTF-8, whatever the console)."""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    return subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout, env=env, **kw)


# --------------------------------------------------------------------------------------------- Python
def venv_dir(override: Optional[str] = None) -> Path:
    if override:
        return Path(override).expanduser().resolve()
    if os.environ.get("SCREENGUARD_VENV"):
        return Path(os.environ["SCREENGUARD_VENV"]).expanduser().resolve()
    if WINDOWS:
        # A short path: deep package folders inside a long project path pass Windows' 260-character limit. Not
        # %LOCALAPPDATA%: the Microsoft Store Python redirects writes there to a private folder.
        return Path.home() / ".screenguard" / "venv"
    return DEMO / ".venv"


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if WINDOWS else "bin/python")


def probe(cmd: List[str]) -> Optional[Tuple[int, int, int, str]]:
    """(major, minor, bits, machine) of a Python, or None if it does not run."""
    try:
        out = output(cmd + ["-c", "import sys,struct,platform;print(sys.version_info[0],sys.version_info[1],"
                                  "struct.calcsize('P')*8,platform.machine())"], timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.match(r"(\d+) (\d+) (\d+) ?(\S*)", out.stdout.strip())
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4).lower()) if out.returncode == 0 and m else None


def version_range(machine: str) -> Tuple[Tuple[int, int], Tuple[int, int]]:
    """Python versions with ready-made packages for the demo (checked on PyPI for every platform, 3.9-3.14)."""
    lo, hi = MIN_PY, NEWEST_TESTED
    if WINDOWS and machine in ("arm64", "aarch64"):
        lo = (3, 11)  # NumPy publishes Windows-on-ARM packages from Python 3.11
    if MACOS and machine in ("x86_64", "i386"):
        hi = (3, 13)  # ONNX Runtime's last Intel-Mac release (1.23) has no Python 3.14 package
    return lo, hi


def suitable(v, strict: bool = True) -> bool:
    if not v or v[2] != 64:
        return False
    lo, hi = version_range(v[3] if len(v) > 3 else platform.machine().lower())
    if v[:2] < lo:
        return False
    return v[:2] <= hi or not strict


def candidate_pythons() -> List[str]:
    """Other Python interpreters on this computer."""
    found: List[str] = []
    if WINDOWS:
        if shutil.which("py"):
            try:  # the Python launcher lists every registered install with its path
                out = output(["py", "-0p"], timeout=30).stdout
                found += re.findall(r"([A-Za-z]:\\[^\r\n]*?python(?:w)?\.exe)", out)
            except (OSError, subprocess.SubprocessError):
                pass
        for base in filter(None, (os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles"))):
            pattern = "Programs/Python/Python3*/python.exe" if base == os.environ.get("LOCALAPPDATA") else "Python3*/python.exe"
            found += [str(p) for p in sorted(Path(base).glob(pattern), reverse=True)]
    else:
        for v in PREFERRED:
            name = f"python{v[0]}.{v[1]}"
            if shutil.which(name):
                found.append(shutil.which(name))
            for d in ("/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin",
                      "/Library/Frameworks/Python.framework/Versions/" + f"{v[0]}.{v[1]}/bin"):
                p = Path(d) / name
                if p.exists():
                    found.append(str(p))
        found += [str(p) for p in sorted((Path.home() / ".pyenv" / "versions").glob("3.*/bin/python3"), reverse=True)]
        if shutil.which("python3"):
            found.append(shutil.which("python3"))
    if shutil.which("uv"):  # uv-managed Pythons
        for v in PREFERRED:
            try:
                out = output(["uv", "python", "find", f"{v[0]}.{v[1]}"], timeout=30)
                if out.returncode == 0 and out.stdout.strip():
                    found.append(out.stdout.strip().splitlines()[-1])
            except (OSError, subprocess.SubprocessError):
                pass
    seen, unique = set(), []
    for f in found:
        key = os.path.normcase(os.path.realpath(f))
        if key not in seen:
            seen.add(key)
            unique.append(f)
    return unique


def best_python() -> Optional[str]:
    scored = []
    for c in candidate_pythons():
        v = probe([c])
        if suitable(v):
            scored.append((PREFERRED.index(v[:2]) if v[:2] in PREFERRED else 99, c))
    return min(scored)[1] if scored else None


def install_python(yes: bool) -> Optional[str]:
    """Offer to install Python 3.12 with the system's package manager; return its path."""
    if WINDOWS and shutil.which("winget"):
        if ask("Install Python 3.12 with winget (for this user only)?", yes):
            run(["winget", "install", "-e", "--id", "Python.Python.3.12", "--scope", "user",
                 "--accept-source-agreements", "--accept-package-agreements"])
    elif MACOS and shutil.which("brew"):
        if ask("Install Python 3.12 with Homebrew?", yes):
            run(["brew", "install", "python@3.12"])
    elif shutil.which("uv"):
        if ask("Install Python 3.12 with uv?", yes):
            run(["uv", "python", "install", "3.12"])
    return best_python()


def python_help() -> str:
    if WINDOWS:
        return ("Install 64-bit Python 3.12 from https://www.python.org/downloads/windows/ (tick 'Add python.exe to "
                "PATH'), or run:  winget install -e --id Python.Python.3.12  then run this installer again.")
    if MACOS:
        return "Install Python 3.12:  brew install python@3.12  (or from https://www.python.org/downloads/macos/)"
    return ("Install Python 3.10 or newer with your package manager, for example:\n"
            "        Ubuntu/Debian:  sudo apt install python3 python3-venv\n"
            "        Fedora:         sudo dnf install python3\n"
            "        Arch:           sudo pacman -S python")


def choose_python(args) -> str:
    """The interpreter that will own the virtual environment."""
    if args.python:
        v = probe([args.python])
        if not suitable(v, strict=False):
            sys.exit(f"      {args.python} is not a 64-bit Python {MIN_PY[0]}.{MIN_PY[1]}+ (found {v}).")
        return args.python
    me = (sys.version_info[0], sys.version_info[1], struct.calcsize("P") * 8, platform.machine().lower())
    if suitable(me):
        return sys.executable
    lo, hi = version_range(me[3])
    why = ("it is 32-bit" if me[2] != 64 else f"Python {me[0]}.{me[1]} is too old for this computer (needs {lo[0]}.{lo[1]}+)"
           if me[:2] < lo else f"Python {me[0]}.{me[1]} is newer than the versions with ready-made packages here "
                               f"(up to {hi[0]}.{hi[1]})")
    say(f"      This Python ({sys.executable}) is not ideal: {why}. Looking for another one ...")
    other = best_python() or install_python(args.yes)
    if other:
        return other
    if suitable(me, strict=False):  # newer than tested: try it rather than give up
        say("      No other Python found; trying this one anyway.")
        return sys.executable
    sys.exit("      No suitable Python found.\n      " + python_help())


# --------------------------------------------------------------------------------------------- virtual environment
def venv_works(vpy: Path) -> bool:
    return vpy.exists() and suitable(probe([str(vpy)]), strict=False) and \
        run([str(vpy), "-m", "pip", "--version"], quiet=True) == 0


def make_venv(py: str, venv: Path) -> Path:
    vpy = venv_python(venv)
    if venv_works(vpy):
        say(f"      Reusing {venv}")
        return vpy
    if venv.exists():
        say(f"      Removing an incomplete environment at {venv}")
        shutil.rmtree(venv, ignore_errors=True)
    venv.parent.mkdir(parents=True, exist_ok=True)
    if run([py, "-m", "venv", str(venv)]) == 0 and venv_works(vpy):
        return vpy
    # Debian/Ubuntu ship venv without pip (package python3-venv). Create it without pip and bootstrap pip.
    say("      The standard venv could not install pip; trying without it ...")
    shutil.rmtree(venv, ignore_errors=True)
    if run([py, "-m", "venv", "--without-pip", str(venv)]) == 0 and vpy.exists():
        if run([str(vpy), "-m", "ensurepip", "--upgrade"], quiet=True) != 0:
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    gp = Path(tmp) / "get-pip.py"
                    say("      Downloading pip from https://bootstrap.pypa.io/get-pip.py")
                    urllib.request.urlretrieve("https://bootstrap.pypa.io/get-pip.py", gp)
                    run([str(vpy), str(gp), "--no-warn-script-location"])
            except Exception as exc:  # noqa: BLE001
                say(f"      Could not download pip: {exc}")
        if venv_works(vpy):
            return vpy
    if run([py, "-m", "virtualenv", "--version"], quiet=True) == 0:
        shutil.rmtree(venv, ignore_errors=True)
        if run([py, "-m", "virtualenv", str(venv)]) == 0 and venv_works(vpy):
            return vpy
    v = probe([py])
    hint = (f"sudo apt install python{v[0]}.{v[1]}-venv" if v and shutil.which("apt-get")
            else "install the 'venv' module of your Python")
    sys.exit(f"      Could not create a virtual environment with {py}.\n      Fix: {hint}, then run this again.")


def pip(vpy: Path, *args: str, retries: int = 2) -> bool:
    cmd = [str(vpy), "-m", "pip", "install", "--disable-pip-version-check", "--prefer-binary", *args]
    for attempt in range(retries):
        if run(cmd) == 0:
            return True
        if attempt + 1 < retries:
            say("      pip failed; trying once more ...")
    return False


# --------------------------------------------------------------------------------------------- Tesseract
def find_tesseract(vpy: Path) -> Optional[str]:
    try:
        out = output([str(vpy), "-c", "from screenguard.ocr.engine import find_tesseract as f; print(f() or '')"],
                     cwd=str(ROOT))
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def tesseract_commands() -> Tuple[Optional[List[List[str]]], str]:
    """Commands that install Tesseract on this system, and a manual instruction."""
    sudo = [] if WINDOWS or (hasattr(os, "geteuid") and os.geteuid() == 0) else ["sudo"]
    if WINDOWS:
        manual = ("Download the installer from https://github.com/UB-Mannheim/tesseract/wiki and run it "
                  "(the default folder is fine).")
        if shutil.which("winget"):
            return [["winget", "install", "-e", "--id", "UB-Mannheim.TesseractOCR", "--accept-source-agreements",
                     "--accept-package-agreements"]], manual
        if shutil.which("choco"):
            return [["choco", "install", "-y", "tesseract"]], manual
        if shutil.which("scoop"):
            return [["scoop", "install", "tesseract"]], manual
        return None, manual
    if MACOS:
        manual = "Install Homebrew (https://brew.sh), then:  brew install tesseract"
        if shutil.which("brew"):
            return [["brew", "install", "tesseract"]], manual
        if shutil.which("port"):
            return [["sudo", "port", "install", "tesseract"]], manual
        return None, manual
    for tool, cmds in (("apt-get", [sudo + ["apt-get", "update"], sudo + ["apt-get", "install", "-y", "tesseract-ocr"]]),
                       ("dnf", [sudo + ["dnf", "install", "-y", "tesseract", "tesseract-langpack-eng"]]),
                       ("yum", [sudo + ["yum", "install", "-y", "tesseract"]]),
                       ("pacman", [sudo + ["pacman", "-S", "--noconfirm", "tesseract", "tesseract-data-eng"]]),
                       ("zypper", [sudo + ["zypper", "install", "-y", "tesseract-ocr", "tesseract-ocr-traineddata-english"]]),
                       ("apk", [sudo + ["apk", "add", "tesseract-ocr", "tesseract-ocr-data-eng"]])):
        if shutil.which(tool):
            return cmds, "Install the package 'tesseract-ocr' (or 'tesseract') with your package manager."
    return None, "Install Tesseract OCR with your package manager."


def setup_tesseract(vpy: Path, args) -> Optional[str]:
    path = find_tesseract(vpy)
    if path:
        say(f"      Found {path}")
        return path
    say("      Tesseract OCR is not installed. The demo works without it (it then reads the page's own text),")
    say("      but with it the demo runs the real pipeline: OCR of the screen pixels.")
    cmds, manual = tesseract_commands()
    if cmds and ask("Install Tesseract now?", args.yes):
        for c in cmds:
            if run(c) != 0 and c[-1] != "update":
                break
        path = find_tesseract(vpy)
        if path:
            say(f"      Installed: {path}")
            return path
        if WINDOWS:
            say("      If the installer is still open, finish it; the demo finds Tesseract the next time it starts.")
    if cmds and not WINDOWS:
        manual = "run:  " + "  &&  ".join(" ".join(c) for c in cmds if c[-1] != "update")
    say(f"      To add it later, {manual[0].lower() + manual[1:]}")
    say("      then start the demo again; it finds Tesseract by itself.")
    return None


# --------------------------------------------------------------------------------------------- main
def self_test(vpy: Path) -> bool:
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    return run([str(vpy), str(DEMO / "server.py"), "--check"], env=env, cwd=str(ROOT)) == 0


def check_files() -> None:
    missing = [p for p in ("static/index.html", "static/js/guard.js", "models/screenguard_demo.onnx",
                           "models/screenguard_demo.json", "models/screenguard_demo.attn.onnx") if not (DEMO / p).exists()]
    if missing:
        hint = ""
        if WINDOWS and len(str(ROOT)) > 120:
            hint = (f"\n      The folder path is long ({len(str(ROOT))} characters); Windows may have skipped files "
                    "while extracting. Move the project to a short path such as C:\\ScreenGuard and try again.")
        sys.exit("      Missing files: " + ", ".join(missing) + hint)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--yes", "-y", action="store_true")
    ap.add_argument("--no-tesseract", action="store_true")
    ap.add_argument("--no-nsfw", action="store_true")
    ap.add_argument("--with-torch", action="store_true")
    ap.add_argument("--python")
    ap.add_argument("--venv")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)

    say("ScreenGuard Live Lab installer")
    say(f"      {platform.system()} {platform.release()} ({platform.machine()}), project at {ROOT}")
    check_files()
    venv = venv_dir(args.venv)
    if args.check:
        vpy = venv_python(venv)
        if not venv_works(vpy):
            sys.exit("      Not installed yet: run this installer without --check.")
        return 0 if self_test(vpy) else 1

    step(1, "Python")
    py = choose_python(args)
    v = probe([py])
    say(f"      Using Python {v[0]}.{v[1]} ({v[2]}-bit, {v[3]}): {py}")

    step(2, "Virtual environment")
    vpy = make_venv(py, venv)
    pip(vpy, "--upgrade", "pip", retries=1)  # an old pip may not know the newest wheel tags

    step(3, "Demo packages (ONNX Runtime, FastAPI, NumPy, Pillow)")
    if not pip(vpy, "-r", str(DEMO / "requirements.txt")):
        say("      The packages could not be installed. Check the internet connection (and proxy settings).")
        if not suitable(v):
            say(f"      Python {v[0]}.{v[1]} may not have ready-made packages here. Install Python 3.12 and run:")
            say("        python demo/install.py --python <path to python3.12>")
        return 1
    if args.with_torch:
        say("      PyTorch (CPU) for Grad-CAM ...")
        idx = [] if MACOS else ["--index-url", "https://download.pytorch.org/whl/cpu"]
        if not pip(vpy, "torch", *idx, retries=1):
            say("      PyTorch was not installed; 'Why?' will use occlusion maps instead of Grad-CAM.")

    step(4, "NSFW expert (optional)")
    if args.no_nsfw:
        say("      Skipped (--no-nsfw).")
    elif not pip(vpy, "nudenet>=3.4", retries=1):
        say("      NudeNet could not be installed; the demo runs without NSFW detection.")

    step(5, "Tesseract OCR (recommended)")
    tess = None if args.no_tesseract else setup_tesseract(vpy, args)
    if args.no_tesseract:
        say("      Skipped (--no-tesseract).")

    step(6, "Self-test")
    ok = self_test(vpy)
    say("")
    if not ok:
        say("Something did not work; see the messages above. The demo may still start: try the start command.")
        return 1
    start = "demo\\start.bat" if WINDOWS else "sh demo/start.sh"
    say("Ready. Start the demo with:")
    say(f"    {start}")
    say(f"(or: \"{vpy}\" demo/server.py --open)")
    if not tess and not args.no_tesseract:
        say("Tesseract is not installed, so the demo reads the page's text instead of OCR (see above to add it).")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        say("\nStopped.")
        sys.exit(130)
