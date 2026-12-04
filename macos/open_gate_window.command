#!/bin/bash
# The desktop window of this kit: the launchers' applies with buttons and boxes (desktop/README.md). Run setup.command first.
# Needs a Python with Tk 8.6 (python.org's installer has it).
VERSION="1.0"
printf '\033]0;%s\007' "FX2 window - kit $VERSION"
echo "==== FX2 window, kit $VERSION ===="
cd "$(dirname "$0")" || exit 1
PY="$PWD/.venv/bin/python"
close() { echo; read -r -p "Press Return to close. "; exit "$1"; }
if [ ! -x "$PY" ]; then
  echo "Python environment missing: run setup.command first."
  close 1
fi
if ! "$PY" -I -c 'import tkinter' 2>/dev/null; then
  echo "This Python has no tkinter. Install Python from python.org, delete macos/.venv and run setup.command again."
  close 1
fi
"$PY" -I -B "$PWD/../desktop/open_gate_window.py"
