#!/bin/bash
set -euo pipefail
mkdir -p __DGX_OPT_ROOT__
if [ ! -d __DGX_OPT_ROOT__/hermes ]; then git clone --depth 1 --branch v0.23.3 https://github.com/NousResearch/hermes-agent.git __DGX_OPT_ROOT__/hermes; fi
python3 -m venv __DGX_OPT_ROOT__/hermes/.venv
__DGX_OPT_ROOT__/hermes/.venv/bin/pip install -e '__DGX_OPT_ROOT__/hermes' > /var/log/tokenfactory-hermes.log 2>&1
curl -fsSL https://nodejs.org/dist/v24.11.1/node-v24.11.1-linux-arm64.tar.xz -o /tmp/tf-node.tar.xz
curl -fsSL https://nodejs.org/dist/v24.11.1/SHASUMS256.txt -o /tmp/tf-node.sha
(cd /tmp && grep ' node-v24.11.1-linux-arm64.tar.xz$' tf-node.sha | sed 's/node-v24.11.1-linux-arm64.tar.xz/tf-node.tar.xz/' | sha256sum -c -)
tar -xJf /tmp/tf-node.tar.xz -C __DGX_OPT_ROOT__
export PATH=__DGX_OPT_ROOT__/node-v24.11.1-linux-arm64/bin:$PATH
npm install --prefix __DGX_OPT_ROOT__/harnesses opencode-ai openclaw > /var/log/tokenfactory-harnesses.log 2>&1
printf 'harnesses-ready\n'
