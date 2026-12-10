#!/bin/bash
set -euo pipefail
stage=__DGX_OPT_ROOT__/staging/glm53-mtp
image=vllm/vllm-openai@sha256:c1c9f6fd5c109ba7f0546a59f5b2f15fb87f64c77782e90a27b648b42a8e67c3
uuid=$(/usr/lib/wsl/lib/nvidia-smi --query-gpu=uuid,name --format=csv,noheader | awk -F', *' '$2 ~ /GB300/ {print $1; exit}')
test -n "$uuid"
test "$(cat /sys/module/page_reporting/parameters/page_reporting_order)" = 9
test "$(findmnt -n -o FSTYPE --target /root/.cache/huggingface/GLM-5.3-Flash-NVFP4)" = ext4
test -s "$stage/verified.json"
base=/root/.cache/tokenfactory-glm53
mkdir -p "$base"/{hf,vllm,flashinfer,triton}
exec docker run --rm --pull never --name vllm-glm53-flash \
 --gpus "device=$uuid" --shm-size=16g --ulimit memlock=-1 --ulimit stack=-1 \
 -p __DGX_LOOPBACK__:8000:8000 -p __DGX_LOOPBACK__:18110:8000 \
 -e NVIDIA_VISIBLE_DEVICES="$uuid" -e CUDA_VISIBLE_DEVICES="$uuid" -e CUDA_DEVICE_ORDER=PCI_BUS_ID \
 -e GLIBC_TUNABLES=glibc.malloc.hugetlb=1 -e VLLM_WSL2_ENABLE_PIN_MEMORY=1 \
 -e PYTHONUNBUFFERED=1 -e HF_HUB_OFFLINE=1 -e TRANSFORMERS_OFFLINE=1 \
 -v "$base/hf:/root/.cache/huggingface" \
 -v /root/.cache/huggingface/GLM-5.3-Flash-NVFP4:/root/.cache/huggingface/GLM-5.3-Flash-NVFP4:ro \
 -v "$base/vllm:/root/.cache/vllm" -v "$base/flashinfer:/root/.cache/flashinfer" -v "$base/triton:/root/.triton" \
 -v "$stage/check_cuda:/opt/verify-gb300:ro" --entrypoint /bin/bash "$image" \
 -c 'set -e; /opt/verify-gb300 "$CUDA_VISIBLE_DEVICES"; exec vllm serve "$@"' station-glm \
 /root/.cache/huggingface/GLM-5.3-Flash-NVFP4 \
 --host __DGX_ANY_ADDRESS__ --port 8000 --served-model-name glm5.3-flash glm-5.3-flash-nvfp4 \
 --tensor-parallel-size 1 --max-num-batched-tokens 8192 --gpu-memory-utilization 0.95 \
 --kv-cache-dtype fp8 --tool-call-parser glm47 --enable-auto-tool-choice --reasoning-parser glm45 \
 --speculative-config '{"method":"mtp","num_speculative_tokens":5}' --max-num-seqs 32
