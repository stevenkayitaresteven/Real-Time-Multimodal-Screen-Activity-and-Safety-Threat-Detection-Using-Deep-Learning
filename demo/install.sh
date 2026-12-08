#!/bin/sh
# ScreenGuard Live Lab: install everything the demo needs on macOS or Linux.
# Run:  sh demo/install.sh      (it finds Python 3 and runs demo/install.py; options are passed on)
cd "$(dirname "$0")/.." || exit 1
for py in python3 python3.12 python3.11 python3.13 python3.10 python3.14 python3.9 python; do
  if command -v "$py" >/dev/null 2>&1 &&
     "$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
    exec "$py" demo/install.py "$@"
  fi
done
echo "Python 3 was not found."
case "$(uname -s)" in
  Darwin) echo "Install it with Homebrew (https://brew.sh):  brew install python@3.12"
          echo "or from https://www.python.org/downloads/macos/ , then run: sh demo/install.sh" ;;
  *)      echo "Install it with your package manager, for example:"
          echo "  Ubuntu/Debian:  sudo apt install python3 python3-venv"
          echo "  Fedora:         sudo dnf install python3"
          echo "then run: sh demo/install.sh" ;;
esac
exit 1
