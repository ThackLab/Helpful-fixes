#!/bin/bash
# Double-click to start Drawing Checker (Mac). Also works on Linux: ./"Start Drawing Checker (Mac).command"
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null; then
  echo "Python 3 was not found. Install it from https://www.python.org/downloads/ and try again."
  read -r -p "Press Enter to close"; exit 1
fi
if [ ! -x .venv/bin/python ]; then
  echo "Setting up for the first time..."
  python3 -m venv .venv || { read -r -p "Setup failed. Press Enter to close"; exit 1; }
fi
.venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt || {
  read -r -p "Setup failed. Check the internet connection. Press Enter to close"; exit 1; }
.venv/bin/python -m drawcheck
