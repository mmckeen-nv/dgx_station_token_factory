#!/bin/bash
set -euo pipefail
source /etc/os-release
test "$ID" = ubuntu && test "$VERSION_ID" = 24.04 && test "$(uname -m)" = aarch64 || exit 1
test -d /run/systemd/system
test "$(cat /sys/module/page_reporting/parameters/page_reporting_order)" = 9
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get --no-remove install -y curl ca-certificates git jq gnupg python3 python3-venv python3-pip python3-pil python3-yaml python3-requests python3-numpy python3-websockets iproute2 bubblewrap build-essential libgl1 libglib2.0-0 libegl1 libxrender1 libxext6 libx11-6 fonts-dejavu-core docker.io xz-utils bzip2 unzip tmux
key=/usr/share/keyrings/nvidia-container-toolkit.gpg
curl --fail --silent --show-error --location https://nvidia.github.io/libnvidia-container/gpgkey | gpg --dearmor > "$key.new"
gpg --show-keys --with-colons "$key.new" | grep -q '^fpr:::::::::C95B321B61E88C1809C4F759DDCAE044F796ECB0:'
mv "$key.new" "$key"
echo "deb [signed-by=$key] https://nvidia.github.io/libnvidia-container/stable/deb/arm64 /" > /etc/apt/sources.list.d/tokenfactory-toolkit.list
apt-get update
apt-get --no-remove install -y nvidia-container-toolkit
nvidia-ctk runtime configure --runtime=docker
systemctl enable docker
systemctl restart docker
