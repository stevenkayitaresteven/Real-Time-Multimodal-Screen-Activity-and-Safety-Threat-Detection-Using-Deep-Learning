#!/bin/sh
# ScreenGuard Live Lab: start the demo on macOS or Linux and open it in the browser.
# Run:  sh demo/start.sh       (options go to demo/server.py, e.g. --host 0.0.0.0)
cd "$(dirname "$0")/.." || exit 1
VPY="${SCREENGUARD_VENV:-demo/.venv}/bin/python"
if [ ! -x "$VPY" ]; then
  echo "The demo is not installed yet. Running the installer first ..."
  sh demo/install.sh || exit 1
fi
exec "$VPY" demo/start.py "$@"
