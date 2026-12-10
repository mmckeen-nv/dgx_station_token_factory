#!/bin/bash
set -euo pipefail
systemctl start tokenfactory-glm
echo "GLM service started. Keep this window open to keep WSL active."
exec sleep infinity
