#!/bin/bash
# The native Hermes terminal uses Git Bash. Pass Windows paths as single arguments.
set -eu
action=${1:-}
shift || true
case "$action" in
  cycle) exec bash /c/CFD/cfd-cycle.sh ;;
  python)
    [[ $# -gt 0 ]] || { echo 'python <script> [arguments]' >&2; exit 2; }
    para_python=$(cat /c/CFD/pvpython-path.txt)
    para_python=${para_python%$'\r'}
    exec "$(cygpath -u "$para_python")" "$@" ;;
  solve)
    [[ $# -eq 1 ]] || { echo 'solve <case.cfg>' >&2; exit 2; }
    exec powershell.exe -NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File 'C:\CFD\Start-Solve.ps1' -Config "$(cygpath -aw "$1")" ;;
  show)
    [[ $# -ge 1 && $# -le 2 ]] || { echo 'show <baseline-volume> [candidate-volume]' >&2; exit 2; }
    args=(-Baseline "$(cygpath -aw "$1")")
    if [[ $# -eq 2 ]]; then args+=(-Candidate "$(cygpath -aw "$2")"); fi
    exec powershell.exe -NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File 'C:\CFD\Show-Pressure.ps1' "${args[@]}" ;;
  *) echo 'Expected cycle, python, solve or show' >&2; exit 2 ;;
esac
