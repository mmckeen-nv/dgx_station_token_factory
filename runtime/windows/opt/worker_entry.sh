#!/bin/bash
set -euo pipefail
export HOME=/home/worker PATH=__DGX_OPT_ROOT__/node-v24.11.1-linux-arm64/bin:__DGX_OPT_ROOT__/hermes/.venv/bin:__DGX_OPT_ROOT__/venv/bin:/usr/bin:/bin
export HERMES_HOME=/home/worker/.hermes OPENAI_API_KEY=__DGX_LOCAL_CLIENT_TAG__ HERMES_DISABLE_LAZY_INSTALLS=1
export JAX_PLATFORMS=cpu
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 QT_QPA_PLATFORM=offscreen
if [[ ${WORKER_USE_EXISTING_PROXY:-0} != 1 ]]; then
 python3 __DGX_OPT_ROOT__/worker_http.py &
 proxy=$!
 trap 'kill $proxy 2>/dev/null || true' EXIT
fi
if [[ -e /run/worker-control/windows-guest-owner ]]; then
  exec /usr/bin/sleep infinity
fi
cd /workspace
exec "$@"
