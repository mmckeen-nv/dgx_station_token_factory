#!/bin/bash
set -e
para_python=$(cat /c/CFD/pvpython-path.txt)
para_python=${para_python%$'\r'}
exec "$(cygpath -u "$para_python")" C:/CFD/guest_cycle.py
