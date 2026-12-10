#!/bin/bash
set -euo pipefail
export CUDA_HOME=__DGX_OPT_ROOT__/venv/lib/python3.12/site-packages/nvidia/cu13
export PATH=__DGX_OPT_ROOT__/venv/bin:$CUDA_HOME/bin:$PATH
export CUDA_DEVICE_ORDER=PCI_BUS_ID
export LIBRARY_PATH=$CUDA_HOME/lib:/usr/lib/wsl/lib:${LIBRARY_PATH:-}
export CUDA_VISIBLE_DEVICES=__DGX_GPU_UUID__
export LD_LIBRARY_PATH=/usr/lib/wsl/lib:${LD_LIBRARY_PATH:-}
exec __DGX_OPT_ROOT__/venv/bin/vllm serve __DGX_OPT_ROOT__/models/GLM-5.3-Flash-NVFP4 \
 --served-model-name glm-5.3-flash-nvfp4 \
 --host __DGX_LOOPBACK__ --port 18110 \
 --disable-flashinfer-autotune --tensor-parallel-size 1 --max-model-len 131072 --max-num-seqs 24 \
 --max-num-batched-tokens 4096 --gpu-memory-utilization 0.78 \
 --kv-cache-memory-bytes 19327352832 --kv-cache-dtype fp8 --enable-auto-tool-choice --tool-call-parser glm47 --reasoning-parser glm47 --compilation-config '{"cudagraph_mode":"FULL_DECODE_ONLY"}'
